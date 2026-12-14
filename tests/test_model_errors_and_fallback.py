"""Unit tests for human-readable Gemini quota/billing errors and GEMINI_FALLBACK_API_KEY failover."""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.agents import runner as agent_runner
from backend.app.config import Settings
from backend.app.main import app
from backend.app.routes.incidents import get_agent_runner
from backend.app.routes.voice import get_live_voice_adapter_factory
from backend.app.services.model_errors import classify_model_error
from backend.db.models import IncidentSession
from backend.db.session import SessionLocal


class _FakeModelError(Exception):
    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class _FakeRunner:
    def __init__(self, *, reply: str | None = None, error: Exception | None = None) -> None:
        self.reply = reply
        self.error = error
        self.calls = 0

    async def run_async(self, *, user_id: str, session_id: str, new_message: Any):
        self.calls += 1
        if self.error is not None:
            raise self.error
        part = SimpleNamespace(function_call=None, function_response=None, text=self.reply or "OK", thought=False)
        event = SimpleNamespace(
            content=SimpleNamespace(parts=[part]),
            is_final_response=lambda: True,
        )
        yield event


class _FailingLiveAdapter:
    def __init__(self, error: Exception) -> None:
        self._error = error

    async def __aenter__(self) -> _FailingLiveAdapter:
        raise self._error

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None


class _TranscriptLiveAdapter:
    """Minimal Live adapter emitting one finalized transcript so chat_incident runs."""

    def __init__(self, transcript: str) -> None:
        self._transcript = transcript
        self._queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    async def __aenter__(self) -> _TranscriptLiveAdapter:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self._queue.put(None)

    async def send_activity_start(self) -> None:
        return None

    async def send_audio_pcm16k(self, pcm_bytes: bytes) -> None:
        return None

    async def send_activity_end(self) -> None:
        await self._queue.put({"type": "input_transcript", "text": self._transcript, "is_final": True})
        await self._queue.put({"type": "listen_turn_complete"})

    async def speak_verbatim(self, text: str) -> None:
        return None

    async def receive_events(self):
        while True:
            item = await self._queue.get()
            if item is None:
                return
            yield item


def test_classify_model_error_variants() -> None:
    billing = classify_model_error(
        _FakeModelError(
            "402 RESOURCE_EXHAUSTED. Your prepayment credits are depleted. Please go to AI Studio.",
            code=402,
        )
    )
    assert billing is not None
    assert billing.status_code == 402
    assert billing.code == "BILLING_CREDITS_DEPLETED"
    assert billing.retryable is False
    assert billing.message == "AI credits exhausted\nWe've run out of available API credits for this project."

    quota = classify_model_error(
        _FakeModelError("429 RESOURCE_EXHAUSTED: Quota exceeded. Please retry in 14.2s.", code=429)
    )
    assert quota is not None
    assert quota.status_code == 429
    assert quota.code == "QUOTA_EXHAUSTED"
    assert quota.retryable is True
    assert quota.retry_after_sec == 14
    assert quota.message == "AI credits exhausted\nWe've run out of available API credits for this project."

    busy = classify_model_error(_FakeModelError("503 UNAVAILABLE: model overloaded", code=503))
    assert busy is not None
    assert busy.status_code == 503
    assert busy.code == "MODEL_UNAVAILABLE"
    assert busy.retryable is True

    auth = classify_model_error(_FakeModelError("401 UNAUTHENTICATED: API_KEY_INVALID", code=401))
    assert auth is not None
    assert auth.status_code == 502
    assert auth.code == "API_AUTH_ERROR"
    assert auth.retryable is False

    assert classify_model_error(ValueError("unrelated local bug")) is None


def test_settings_gemini_api_keys_order_and_dedup() -> None:
    cfg = Settings(
        _env_file=None,
        gemini_api_key="primary-key",
        gemini_fallback_api_key="fallback-key",
    )
    assert cfg.gemini_api_keys == ["primary-key", "fallback-key"]

    same = Settings(
        _env_file=None,
        gemini_api_key="same-key",
        gemini_fallback_api_key="same-key",
    )
    assert same.gemini_api_keys == ["same-key"]

    placeholders = Settings(
        _env_file=None,
        gemini_api_key="your-gemini-api-key",
        gemini_fallback_api_key="real-fallback-key",
    )
    assert placeholders.gemini_api_keys == ["real-fallback-key"]


def test_runner_fails_fast_on_402_without_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    primary = _FakeRunner(error=_FakeModelError("402 RESOURCE_EXHAUSTED prepayment credits depleted", code=402))
    sleep_calls: list[float] = []

    async def _fake_sleep(sec: float) -> None:
        sleep_calls.append(sec)

    monkeypatch.setattr(agent_runner, "_runner", primary)
    monkeypatch.setattr(agent_runner, "_get_fallback_runner", lambda: None)
    monkeypatch.setattr(agent_runner, "_get_fallback_model_runners", lambda: [])
    monkeypatch.setattr(agent_runner.asyncio, "sleep", _fake_sleep)

    with pytest.raises(_FakeModelError):
        asyncio.run(agent_runner.run_agent_turn_async("K-402 alarm E-914", max_retries=3))

    assert primary.calls == 1
    assert sleep_calls == []


def test_runner_switches_to_fallback_key_when_primary_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    primary = _FakeRunner(error=_FakeModelError("402 RESOURCE_EXHAUSTED prepayment credits depleted", code=402))
    fallback = _FakeRunner(reply="Fallback key succeeded for CNC K-402.")
    sleep_calls: list[float] = []

    async def _fake_sleep(sec: float) -> None:
        sleep_calls.append(sec)

    monkeypatch.setattr(agent_runner, "_runner", primary)
    monkeypatch.setattr(agent_runner, "_get_fallback_runner", lambda: fallback)
    monkeypatch.setattr(agent_runner, "_get_fallback_model_runners", lambda: [])
    monkeypatch.setattr(agent_runner.asyncio, "sleep", _fake_sleep)

    result = asyncio.run(agent_runner.run_agent_turn_async("K-402 alarm E-914", max_retries=3))

    assert primary.calls == 1
    assert fallback.calls == 1
    assert sleep_calls == []
    assert result.reply == "Fallback key succeeded for CNC K-402."


def test_runner_raises_when_both_primary_and_fallback_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    primary = _FakeRunner(error=_FakeModelError("402 RESOURCE_EXHAUSTED prepayment credits depleted", code=402))
    fallback = _FakeRunner(error=_FakeModelError("429 RESOURCE_EXHAUSTED quota exceeded", code=429))

    async def _fake_sleep(sec: float) -> None:
        return None

    monkeypatch.setattr(agent_runner, "_runner", primary)
    monkeypatch.setattr(agent_runner, "_get_fallback_runner", lambda: fallback)
    monkeypatch.setattr(agent_runner, "_get_fallback_model_runners", lambda: [])
    monkeypatch.setattr(agent_runner.asyncio, "sleep", _fake_sleep)

    with pytest.raises(_FakeModelError) as exc_info:
        asyncio.run(agent_runner.run_agent_turn_async("K-402 alarm E-914", max_retries=1))

    assert primary.calls == 1
    assert fallback.calls == 2
    assert "429" in str(exc_info.value)


def test_chat_endpoint_returns_human_readable_quota_and_billing_errors() -> None:
    sid_402 = f"test-err-{uuid.uuid4().hex[:8]}"
    sid_429 = f"test-err-{uuid.uuid4().hex[:8]}"

    async def _raise_402(message: str, session_id: str | None = None, user_id: str = "tech") -> Any:
        raise _FakeModelError("402 RESOURCE_EXHAUSTED. Your prepayment credits are depleted.", code=402)

    async def _raise_429(message: str, session_id: str | None = None, user_id: str = "tech") -> Any:
        raise _FakeModelError("429 RESOURCE_EXHAUSTED: Quota exceeded. Retry in 12s.", code=429)

    client = TestClient(app)
    try:
        app.dependency_overrides[get_agent_runner] = lambda: _raise_402
        resp_402 = client.post(
            "/api/incidents/chat",
            json={"message": "CNC K-402 alarm E-914", "session_id": sid_402, "machine_id": "K-402"},
        )
        assert resp_402.status_code == 402
        assert resp_402.json()["detail"] == "AI credits exhausted\nWe've run out of available API credits for this project."

        app.dependency_overrides[get_agent_runner] = lambda: _raise_429
        resp_429 = client.post(
            "/api/incidents/chat",
            json={"message": "CNC K-402 alarm E-914", "session_id": sid_429, "machine_id": "K-402"},
        )
        assert resp_429.status_code == 429
        assert resp_429.headers.get("retry-after") == "12"
        assert resp_429.json()["detail"] == "AI credits exhausted\nWe've run out of available API credits for this project."
    finally:
        app.dependency_overrides.pop(get_agent_runner, None)
        with SessionLocal() as db:
            for sid in (sid_402, sid_429):
                rec = db.get(IncidentSession, sid)
                if rec is not None:
                    db.delete(rec)
            db.commit()


def test_voice_endpoint_surfaces_human_readable_quota_and_billing_errors() -> None:
    sid_live = f"test-verr-{uuid.uuid4().hex[:8]}"
    sid_chat = f"test-verr-{uuid.uuid4().hex[:8]}"

    async def _raise_429(message: str, session_id: str | None = None, user_id: str = "tech") -> Any:
        raise _FakeModelError("429 RESOURCE_EXHAUSTED: Quota exceeded.", code=429)

    client = TestClient(app)
    try:
        # 1. Live adapter fails on connect with 402
        app.dependency_overrides[get_live_voice_adapter_factory] = lambda: (
            lambda: _FailingLiveAdapter(_FakeModelError("402 prepayment credits depleted", code=402))
        )
        with client.websocket_connect(f"/api/voice/{sid_live}?machine_id=K-402") as ws:
            ready = ws.receive_json()
            assert ready["type"] == "session_ready"
            err = ws.receive_json()
            assert err["type"] == "error"
            assert err["code"] == "BILLING_CREDITS_DEPLETED"
            assert err["message"] == "AI credits exhausted\nWe've run out of available API credits for this project."

        # 2. Live adapter succeeds, ADK chat runner hits 429 quota
        app.dependency_overrides[get_live_voice_adapter_factory] = lambda: (
            lambda: _TranscriptLiveAdapter("CNC K-402 alarm E-914")
        )
        app.dependency_overrides[get_agent_runner] = lambda: _raise_429
        with client.websocket_connect(f"/api/voice/{sid_chat}?machine_id=K-402") as ws:
            assert ws.receive_json()["type"] == "session_ready"
            ws.send_json({"type": "activity_start"})
            assert ws.receive_json()["type"] == "ptt_started"
            ws.send_json({"type": "activity_end"})
            ev_tr = ws.receive_json()
            assert ev_tr["type"] == "input_transcript"
            ev_err = ws.receive_json()
            assert ev_err["type"] == "error"
            assert ev_err["code"] == "QUOTA_EXHAUSTED"
            assert ev_err["message"] == "AI credits exhausted\nWe've run out of available API credits for this project."
    finally:
        app.dependency_overrides.pop(get_agent_runner, None)
        app.dependency_overrides.pop(get_live_voice_adapter_factory, None)
        with SessionLocal() as db:
            for sid in (sid_live, sid_chat):
                rec = db.get(IncidentSession, sid)
                if rec is not None:
                    db.delete(rec)
            db.commit()



def test_settings_gemini_models_order_and_dedup() -> None:
    cfg = Settings(
        _env_file=None,
        gemini_model="gemini-3.5-flash-lite",
        gemini_fallback_model="gemini-2.5-flash, gemini-2.5-flash-lite",
    )
    assert cfg.gemini_models == ["gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-2.5-flash-lite"]

    same = Settings(
        _env_file=None,
        gemini_model="gemini-3.5-flash-lite",
        gemini_fallback_model="gemini-3.5-flash-lite, gemini-2.5-flash, gemini-2.5-flash",
    )
    assert same.gemini_models == ["gemini-3.5-flash-lite", "gemini-2.5-flash"]

    empty = Settings(
        _env_file=None,
        gemini_model="gemini-3.5-flash-lite",
        gemini_fallback_model=" , ",
    )
    assert empty.gemini_models == ["gemini-3.5-flash-lite"]


def test_runner_switches_to_fallback_model_on_503_overload(monkeypatch: pytest.MonkeyPatch) -> None:
    primary = _FakeRunner(error=_FakeModelError("503 UNAVAILABLE: high demand", code=503))
    fallback_key = _FakeRunner(error=_FakeModelError("503 UNAVAILABLE: high demand", code=503))
    flash_tier = _FakeRunner(error=_FakeModelError("503 UNAVAILABLE: high demand", code=503))
    final_fallback = _FakeRunner(reply="Final fallback model succeeded for CNC K-402.")
    sleep_calls: list[float] = []

    async def _fake_sleep(sec: float) -> None:
        sleep_calls.append(sec)

    monkeypatch.setattr(agent_runner, "_runner", primary)
    monkeypatch.setattr(agent_runner, "_get_fallback_runner", lambda: fallback_key)
    monkeypatch.setattr(
        agent_runner,
        "_get_fallback_model_runners",
        lambda: [
            ("fallback-model (gemini-3.5-flash-lite)", flash_tier),
            ("fallback-model (gemini-2.5-flash)", final_fallback),
        ],
    )
    monkeypatch.setattr(agent_runner.asyncio, "sleep", _fake_sleep)

    result = asyncio.run(agent_runner.run_agent_turn_async("K-402 alarm E-914", max_retries=3))

    assert primary.calls == 1
    assert fallback_key.calls == 1
    assert flash_tier.calls == 1
    assert final_fallback.calls == 1
    assert sleep_calls == []
    assert result.reply == "Final fallback model succeeded for CNC K-402."
