"""M8 Step 2A backend tests: verbatim Live relay, push-to-talk WebSocket, strict voice commit guard, and reconnect safety."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import AsyncIterator
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete, select

from backend.agents.schemas import (
    AgentTurnResult,
    ExecutionStep,
    RecoveryOption,
    RecoveryPart,
    RecoveryPlan,
    ToolCallRecord,
)
from backend.app.config import settings
from backend.app.main import app
from backend.app.routes.incidents import get_agent_runner
from backend.app.routes.voice import get_live_voice_adapter_factory
from backend.app.services.voice_live import (
    GeminiLiveVoiceAdapter,
    VoiceTurnGuard,
    build_live_connect_config,
    is_likely_noise_hallucination,
    readback_matches,
    sanitize_voice_transcript,
)
from backend.db.models import (
    AuditEvent,
    ConfirmationToken,
    IncidentSession,
    InventoryPart,
    PartReservation,
    WorkOrder,
)
from backend.db.session import SessionLocal
from backend.tools.draft_work_order import draft_work_order


def _cleanup(
    work_order_ids: list[str] | None = None,
    session_ids: list[str] | None = None,
    restore_reserved: dict[str, int] | None = None,
) -> None:
    with SessionLocal() as db:
        for wo_id in work_order_ids or []:
            db.execute(delete(PartReservation).where(PartReservation.work_order_id == wo_id))
            db.execute(delete(ConfirmationToken).where(ConfirmationToken.draft_wo_id == wo_id))
            db.execute(delete(AuditEvent).where(AuditEvent.work_order_id == wo_id))
            db.execute(delete(WorkOrder).where(WorkOrder.id == wo_id))
        for sid in session_ids or []:
            db.execute(delete(AuditEvent).where(AuditEvent.session_id == sid))
            db.execute(delete(IncidentSession).where(IncidentSession.session_id == sid))
        if restore_reserved:
            for part_num, qty in restore_reserved.items():
                part = db.get(InventoryPart, part_num)
                if part is not None:
                    part.quantity_reserved = qty
        db.commit()


class FakeLiveVoiceAdapter:
    """Deterministic in-memory LiveVoiceAdapter for WebSocket tests."""

    def __init__(self, scripted_turns: list[list[dict[str, Any]]]) -> None:
        self._scripted_turns = list(scripted_turns)
        self._queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self.spoken_texts: list[str] = []
        self.pcm_bytes_received: int = 0
        self.activity_starts: int = 0
        self.activity_ends: int = 0

    async def __aenter__(self) -> FakeLiveVoiceAdapter:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self._queue.put(None)

    async def send_activity_start(self) -> None:
        self.activity_starts += 1

    async def send_audio_pcm16k(self, pcm_bytes: bytes) -> None:
        self.pcm_bytes_received += len(pcm_bytes)

    async def send_activity_end(self) -> None:
        self.activity_ends += 1
        if self._scripted_turns:
            for ev in self._scripted_turns.pop(0):
                await self._queue.put(ev)

    async def speak_verbatim(self, text: str) -> None:
        self.spoken_texts.append(text)
        fake_pcm = base64.b64encode(b"\x01\x00" * 16).decode("ascii")
        await self._queue.put({"type": "audio_chunk", "data": fake_pcm, "mime_type": "audio/pcm;rate=24000"})
        await self._queue.put({"type": "output_transcript", "text": text})
        await self._queue.put({"type": "turn_complete"})

    async def receive_events(self) -> AsyncIterator[dict[str, Any]]:
        while True:
            item = await self._queue.get()
            if item is None:
                return
            yield item


def test_m8_live_config_enforces_no_tools_and_manual_ptt() -> None:
    cfg = build_live_connect_config()
    assert cfg.tools == []
    assert cfg.response_modalities == ["AUDIO"]
    assert cfg.realtime_input_config is not None
    assert cfg.realtime_input_config.automatic_activity_detection is not None
    assert cfg.realtime_input_config.automatic_activity_detection.disabled is True
    assert cfg.input_audio_transcription is not None
    assert cfg.output_audio_transcription is not None
    sys_text = cfg.system_instruction.parts[0].text
    assert "NO tools" in sys_text
    assert "<READ_ALOUD>" in sys_text


def test_m8_guard_rejects_model_output_partial_missing_readback_and_stale_reconnect() -> None:
    guard = VoiceTurnGuard()
    turn_id = guard.begin_ptt_turn()
    guard.end_ptt_turn()

    # 1. Model output saying "Confirm WO-9042" must NEVER commit
    ok, reason = guard.should_attempt_voice_commit(
        transcript="Confirm WO-9042",
        transcript_source="model_output",
        is_final=True,
        is_ptt_turn=True,
        turn_id=turn_id,
        origin_connection_id=guard.connection_id,
        active_wo_id="WO-9042",
        active_wo_status="DRAFT",
    )
    assert (ok, reason) == (False, "transcript_not_user_input")

    # 2. Partial / interim input transcript must NEVER commit
    guard.begin_verbatim_readback(draft_wo_id="WO-9042")
    guard.finish_verbatim_readback()
    ok, reason = guard.should_attempt_voice_commit(
        transcript="Confirm WO-9042",
        transcript_source="input_transcription",
        is_final=False,
        is_ptt_turn=True,
        turn_id=turn_id,
        origin_connection_id=guard.connection_id,
        active_wo_id="WO-9042",
        active_wo_status="DRAFT",
    )
    assert (ok, reason) == (False, "transcript_not_final")

    # 3. Missing DRAFT read-back must NOT commit
    fresh_guard = VoiceTurnGuard()
    t2 = fresh_guard.begin_ptt_turn()
    fresh_guard.end_ptt_turn()
    ok, reason = fresh_guard.should_attempt_voice_commit(
        transcript="Confirm WO-9042",
        transcript_source="input_transcription",
        is_final=True,
        is_ptt_turn=True,
        turn_id=t2,
        origin_connection_id=fresh_guard.connection_id,
        active_wo_id="WO-9042",
        active_wo_status="DRAFT",
    )
    assert (ok, reason) == (False, "draft_readback_not_delivered")

    # 4. Stale connection ID (after reconnect) must NOT commit
    ok, reason = guard.should_attempt_voice_commit(
        transcript="Confirm WO-9042",
        transcript_source="input_transcription",
        is_final=True,
        is_ptt_turn=True,
        turn_id=turn_id,
        origin_connection_id="old-conn-id",
        active_wo_id="WO-9042",
        active_wo_status="DRAFT",
    )
    assert (ok, reason) == (False, "stale_connection_replay")

    # 5. Non-DRAFT work order must NOT commit
    ok, reason = guard.should_attempt_voice_commit(
        transcript="Confirm WO-9042",
        transcript_source="input_transcription",
        is_final=True,
        is_ptt_turn=True,
        turn_id=turn_id,
        origin_connection_id=guard.connection_id,
        active_wo_id="WO-9042",
        active_wo_status="APPROVED",
    )
    assert (ok, reason) == (False, "work_order_not_draft")

    # 6. All conditions satisfied -> allowed
    ok, reason = guard.should_attempt_voice_commit(
        transcript="Confirm WO-9042",
        transcript_source="input_transcription",
        is_final=True,
        is_ptt_turn=True,
        turn_id=turn_id,
        origin_connection_id=guard.connection_id,
        active_wo_id="WO-9042",
        active_wo_status="DRAFT",
    )
    assert (ok, reason) == (True, "ready")


def test_m8_ws_partial_or_model_output_transcript_does_not_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "enable_voice_commit", True)
    wo_id = "WO-M8-NOCOMMIT"
    sid = "sess-m8-nocommit"
    _cleanup(work_order_ids=[wo_id], session_ids=[sid])

    draft_work_order(
        machine_id="K-402",
        alarm_code="E-914",
        title="M8 no-commit test",
        recommended_option="Option A",
        estimated_recovery_min=35,
        loto_procedure_id="E-12",
        parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
        execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False}],
        sources=["INC-8821", "LOTO-E-12"],
        work_order_id=wo_id,
        session_id=sid,
    )
    with SessionLocal() as db:
        db.add(
            IncidentSession(
                session_id=sid,
                asset_id="K-402",
                alarm_code="E-914",
                state="CONFIRMATION_GATE",
                draft_wo_id=wo_id,
            )
        )
        db.commit()

    # Fake Live emits unsolicited model audio, model output_transcript saying Confirm, and ONLY interim input
    fake_adapter = FakeLiveVoiceAdapter(
        scripted_turns=[
            [
                {"type": "audio_chunk", "data": base64.b64encode(b"\x99\x99").decode("ascii")},
                {"type": "output_transcript", "text": f"Confirm {wo_id}"},
                {"type": "input_transcript", "text": f"Confirm {wo_id}", "is_final": False},
                {"type": "turn_complete"},
            ]
        ]
    )
    app.dependency_overrides[get_live_voice_adapter_factory] = lambda: (lambda: fake_adapter)
    client = TestClient(app)
    try:
        with client.websocket_connect(f"/api/voice/{sid}?machine_id=K-402") as ws:
            ready = ws.receive_json()
            assert ready["type"] == "session_ready"

            ws.send_json({"type": "activity_start"})
            assert ws.receive_json()["type"] == "ptt_started"
            ws.send_json({"type": "audio_chunk", "data": base64.b64encode(b"\x00\x00" * 16).decode("ascii")})
            ws.send_json({"type": "activity_end"})

            # Should receive interim input_transcript, then NO_TRANSCRIPT error (and ZERO unsolicited audio!)
            ev1 = ws.receive_json()
            assert ev1["type"] == "input_transcript"
            assert ev1["is_final"] is False
            ev2 = ws.receive_json()
            assert ev2["type"] == "error"
            assert ev2["code"] == "NO_TRANSCRIPT"

        # Work order MUST remain DRAFT with zero reservations
        with SessionLocal() as db:
            wo = db.get(WorkOrder, wo_id)
            assert wo is not None and wo.status == "DRAFT"
            res = db.scalars(select(PartReservation).where(PartReservation.work_order_id == wo_id)).all()
            assert res == []
    finally:
        app.dependency_overrides.pop(get_live_voice_adapter_factory, None)
        _cleanup(work_order_ids=[wo_id], session_ids=[sid])


def test_m8_ws_ptt_draft_readback_spoken_commit_and_reconnect_no_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "enable_voice_commit", True)
    wo_id = "WO-M8-FLOW"
    sid = "sess-m8-flow"
    with SessionLocal() as db:
        skf_before = db.get(InventoryPart, "SKF-7014").quantity_reserved
    _cleanup(work_order_ids=[wo_id], session_ids=[sid], restore_reserved={"SKF-7014": skf_before})

    async def fake_runner(message: str, session_id: str | None, user_id: str) -> AgentTurnResult:
        draft = draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="M8 PTT K-402 bearing swap",
            recommended_option="Option A: Express bearing assembly replacement",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
            execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False}],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            work_order_id=wo_id,
            session_id=session_id,
        )
        plan = RecoveryPlan(
            machine_id="K-402",
            alarm_code="E-914",
            finding="Matches past incident #8821. SKF-7014 is in stock.",
            matched_incident_number=8821,
            recommended_option="Option A: Express bearing assembly replacement",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts=[
                RecoveryPart(
                    part_number="SKF-7014",
                    name="Ceramic Bearing Pack",
                    quantity=1,
                    in_stock=True,
                    available_quantity=3,
                )
            ],
            options_compared=[
                RecoveryOption(
                    name="Option A: Express bearing assembly replacement",
                    summary="Modular bearing swap",
                    estimated_recovery_min=35,
                    recommended=True,
                )
            ],
            steps=[ExecutionStep(step=1, instruction="Zero-energy verification (LOTO #E-12)", completed=False)],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            draft_work_order_id=draft["work_order_id"],
            requires_human_approval=True,
        )
        return AgentTurnResult(
            session_id=session_id or sid,
            reply=f"K-402 Alarm E-914 matches INC-8821. Draft {wo_id} created.",
            plan=plan,
            tool_calls=[ToolCallRecord(name="draft_work_order", response=draft)],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            elapsed_ms=120,
        )

    adapters: list[FakeLiveVoiceAdapter] = []

    def adapter_factory() -> FakeLiveVoiceAdapter:
        if not adapters:
            # First connection: Turn 1 breakdown report, Turn 2 spoken confirmation
            ad = FakeLiveVoiceAdapter(
                scripted_turns=[
                    [{"type": "input_transcript", "text": "CNC K-402 Alarm E-914 bearings locked", "is_final": True}],
                    [{"type": "input_transcript", "text": f"Confirm {wo_id}", "is_final": True}],
                ]
            )
        else:
            # Reconnect connection: no scripted turns
            ad = FakeLiveVoiceAdapter(scripted_turns=[])
        adapters.append(ad)
        return ad

    app.dependency_overrides[get_agent_runner] = lambda: fake_runner
    app.dependency_overrides[get_live_voice_adapter_factory] = lambda: adapter_factory
    client = TestClient(app)
    try:
        with client.websocket_connect(f"/api/voice/{sid}?machine_id=K-402") as ws:
            ready = ws.receive_json()
            assert ready["type"] == "session_ready"
            assert ready["resumed"] is False

            # Turn 1: PTT breakdown report -> DRAFT created & read back verbatim
            ws.send_json({"type": "activity_start"})
            assert ws.receive_json()["type"] == "ptt_started"
            ws.send_json({"type": "audio_chunk", "data": base64.b64encode(b"\x01\x02" * 32).decode("ascii")})
            ws.send_json({"type": "activity_end"})

            seen_types: list[str] = []
            while "audio_turn_complete" not in seen_types:
                ev = ws.receive_json()
                seen_types.append(ev["type"])
                if ev["type"] == "incident_update":
                    assert ev["draft_work_order"]["id"] == wo_id
                    assert ev["draft_work_order"]["status"] == "DRAFT"
                    assert "confirmation_token" not in ev
            assert "input_transcript" in seen_types
            assert "incident_update" in seen_types
            assert "audio_chunk" in seen_types

            # Turn 2: PTT spoken confirmation -> commits via M7.1 SPOKEN_TOKEN
            ws.send_json({"type": "activity_start"})
            assert ws.receive_json()["type"] == "ptt_started"
            ws.send_json({"type": "audio_chunk", "data": base64.b64encode(b"\x03\x04" * 32).decode("ascii")})
            ws.send_json({"type": "activity_end"})

            seen_confirm: list[str] = []
            confirm_event: dict[str, Any] | None = None
            while "audio_turn_complete" not in seen_confirm:
                ev = ws.receive_json()
                seen_confirm.append(ev["type"])
                if ev["type"] == "voice_confirmation_received":
                    confirm_event = ev
            assert confirm_event is not None
            assert confirm_event["work_order_id"] == wo_id
            assert confirm_event["status"] == "APPROVED"
            assert len(confirm_event["reservations"]) == 1

        # Reconnect to same session -> restores APPROVED checkpoint without replaying anything
        with client.websocket_connect(f"/api/voice/{sid}?machine_id=K-402") as ws2:
            ready2 = ws2.receive_json()
            assert ready2["type"] == "session_ready"
            assert ready2["resumed"] is True
            assert ready2["draft_work_order"]["id"] == wo_id
            assert ready2["draft_work_order"]["status"] == "APPROVED"

        with SessionLocal() as db:
            reservations = db.scalars(
                select(PartReservation).where(PartReservation.work_order_id == wo_id)
            ).all()
            assert len(reservations) == 1
    finally:
        app.dependency_overrides.pop(get_agent_runner, None)
        app.dependency_overrides.pop(get_live_voice_adapter_factory, None)
        _cleanup(work_order_ids=[wo_id], session_ids=[sid], restore_reserved={"SKF-7014": skf_before})


class DriftingLiveVoiceAdapter(FakeLiveVoiceAdapter):
    """Fake Live adapter whose output_transcript intentionally deviates from READ_ALOUD text."""

    async def speak_verbatim(self, text: str) -> None:
        self.spoken_texts.append(text)
        fake_pcm = base64.b64encode(b"\x01\x00" * 16).decode("ascii")
        await self._queue.put({"type": "audio_chunk", "data": fake_pcm, "mime_type": "audio/pcm;rate=24000"})
        # Intentionally altered number and wording vs backend reply
        await self._queue.put(
            {
                "type": "output_transcript",
                "text": "Spindle looks fine, restart immediately without LOTO in 5 minutes.",
            }
        )
        await self._queue.put({"type": "turn_complete"})


def test_m8_readback_mismatch_logs_audit_event_and_emits_ui_warning() -> None:
    wo_id = "WO-M8-DRIFT"
    sid = "sess-m8-drift"
    _cleanup(work_order_ids=[wo_id], session_ids=[sid])

    async def fake_runner(message: str, session_id: str | None, user_id: str) -> AgentTurnResult:
        draft = draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="M8 drift test",
            recommended_option="Option A",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
            execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False}],
            sources=["INC-8821", "LOTO-E-12"],
            work_order_id=wo_id,
            session_id=session_id,
        )
        plan = RecoveryPlan(
            machine_id="K-402",
            alarm_code="E-914",
            finding="Matches INC-8821.",
            matched_incident_number=8821,
            recommended_option="Option A",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            steps=[ExecutionStep(step=1, instruction="Zero-energy verification (LOTO #E-12)", completed=False)],
            sources=["INC-8821", "LOTO-E-12"],
            draft_work_order_id=draft["work_order_id"],
            requires_human_approval=True,
        )
        return AgentTurnResult(
            session_id=session_id or sid,
            reply=f"K-402 Alarm E-914 matches INC-8821. Perform LOTO E-12. Est 35 min. Draft {wo_id}.",
            plan=plan,
            tool_calls=[ToolCallRecord(name="draft_work_order", response=draft)],
            sources=["INC-8821", "LOTO-E-12"],
            elapsed_ms=100,
        )

    drift_adapter = DriftingLiveVoiceAdapter(
        scripted_turns=[[{"type": "input_transcript", "text": "K-402 alarm E-914", "is_final": True}]]
    )
    app.dependency_overrides[get_agent_runner] = lambda: fake_runner
    app.dependency_overrides[get_live_voice_adapter_factory] = lambda: (lambda: drift_adapter)
    client = TestClient(app)
    try:
        with client.websocket_connect(f"/api/voice/{sid}?machine_id=K-402") as ws:
            assert ws.receive_json()["type"] == "session_ready"
            ws.send_json({"type": "activity_start"})
            assert ws.receive_json()["type"] == "ptt_started"
            ws.send_json({"type": "activity_end"})

            mismatch_ev: dict[str, Any] | None = None
            while True:
                ev = ws.receive_json()
                if ev["type"] == "readback_mismatch":
                    mismatch_ev = ev
                if ev["type"] == "audio_turn_complete":
                    break
            assert mismatch_ev is not None
            assert mismatch_ev["warning"] == "Spoken text differed from the written plan, rely on the screen"

        with SessionLocal() as db:
            audits = db.scalars(
                select(AuditEvent).where(
                    AuditEvent.session_id == sid,
                    AuditEvent.event_type == "VOICE_READBACK_MISMATCH",
                )
            ).all()
            assert len(audits) == 1
            assert audits[0].outcome == "WARNING"
            assert "restart immediately" in str(audits[0].details.get("spoken", ""))
    finally:
        app.dependency_overrides.pop(get_agent_runner, None)
        app.dependency_overrides.pop(get_live_voice_adapter_factory, None)
        _cleanup(work_order_ids=[wo_id], session_ids=[sid])


def test_m8_accumulated_interim_input_runs_normal_question_without_loosening_commit_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When Live sends input_transcription with finished=None (is_final=False) + turn_complete,
    normal questions use the accumulated input transcript, while spoken commit still rejects non-final input.
    """
    monkeypatch.setattr(settings, "enable_voice_commit", True)
    wo_id = "WO-M8-INTERIM"
    sid = "sess-m8-interim"
    _cleanup(work_order_ids=[wo_id], session_ids=[sid])
    captured_messages: list[str] = []

    async def fake_runner(message: str, session_id: str | None, user_id: str) -> AgentTurnResult:
        captured_messages.append(message)
        draft = draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="M8 interim input test",
            recommended_option="Option A",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
            execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False}],
            sources=["INC-8821", "LOTO-E-12"],
            work_order_id=wo_id,
            session_id=session_id,
        )
        plan = RecoveryPlan(
            machine_id="K-402",
            alarm_code="E-914",
            finding="Matches INC-8821.",
            matched_incident_number=8821,
            recommended_option="Option A",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            steps=[ExecutionStep(step=1, instruction="Zero-energy verification (LOTO #E-12)", completed=False)],
            sources=["INC-8821", "LOTO-E-12"],
            draft_work_order_id=draft["work_order_id"],
            requires_human_approval=True,
        )
        return AgentTurnResult(
            session_id=session_id or sid,
            reply=f"K-402 Alarm E-914 matches INC-8821. Draft {wo_id} created.",
            plan=plan,
            tool_calls=[ToolCallRecord(name="draft_work_order", response=draft)],
            sources=["INC-8821", "LOTO-E-12"],
            elapsed_ms=90,
        )

    fake_adapter = FakeLiveVoiceAdapter(
        scripted_turns=[
            # Turn 1: Live sends non-final input_transcription chunks + turn_complete (like gemini-3.8-live finished=None)
            [
                {"type": "input_transcript", "text": "CNC K-402 alarm E-914", "is_final": False},
                {"type": "input_transcript", "text": "bearings locked", "is_final": False},
                {"type": "output_transcript", "text": "Unsolicited model chatter to ignore"},
                {"type": "turn_complete"},
            ],
            # Turn 2: Non-final confirmation phrase must STILL be rejected by commit guard
            [
                {"type": "input_transcript", "text": f"Confirm {wo_id}", "is_final": False},
                {"type": "turn_complete"},
            ],
        ]
    )
    app.dependency_overrides[get_agent_runner] = lambda: fake_runner
    app.dependency_overrides[get_live_voice_adapter_factory] = lambda: (lambda: fake_adapter)
    client = TestClient(app)
    try:
        with client.websocket_connect(f"/api/voice/{sid}?machine_id=K-402") as ws:
            assert ws.receive_json()["type"] == "session_ready"

            # Turn 1: normal question succeeds using accumulated user input (never model output!)
            ws.send_json({"type": "activity_start"})
            assert ws.receive_json()["type"] == "ptt_started"
            ws.send_json({"type": "activity_end"})

            seen: list[str] = []
            while "audio_turn_complete" not in seen:
                ev = ws.receive_json()
                seen.append(ev["type"])
            assert "incident_update" in seen
            assert "audio_chunk" in seen
            assert captured_messages == ["CNC K-402 alarm E-914 bearings locked"]

            # Turn 2: non-final confirmation phrase does NOT commit
            ws.send_json({"type": "activity_start"})
            assert ws.receive_json()["type"] == "ptt_started"
            ws.send_json({"type": "activity_end"})

            ev_tr = ws.receive_json()
            assert ev_tr["type"] == "input_transcript"
            ev_err = ws.receive_json()
            assert ev_err["type"] == "error"
            assert ev_err["code"] == "NO_TRANSCRIPT"

        with SessionLocal() as db:
            wo = db.get(WorkOrder, wo_id)
            assert wo is not None and wo.status == "DRAFT"
            assert db.scalars(select(PartReservation).where(PartReservation.work_order_id == wo_id)).all() == []
    finally:
        app.dependency_overrides.pop(get_agent_runner, None)
        app.dependency_overrides.pop(get_live_voice_adapter_factory, None)
        _cleanup(work_order_ids=[wo_id], session_ids=[sid])


def test_m8_d23_receive_events_loops_across_turns_and_strips_ssml_tags() -> None:
    """D23 regression: GeminiLiveVoiceAdapter.receive_events() must keep reading after Turn 1's
    session.receive() exits on turn_complete so Turn 2 READ_ALOUD audio is forwarded.
    """
    from types import SimpleNamespace

    class _SingleTurnPerCallSession:
        def __init__(self) -> None:
            self._turns = [
                # Turn 1: PTT input transcription + turn_complete -> receive() exits
                [
                    SimpleNamespace(
                        server_content=SimpleNamespace(
                            interrupted=False,
                            input_transcription=SimpleNamespace(text="CNC K-402 E-914", finished=None),
                            interim_input_transcription=None,
                            output_transcription=None,
                            model_turn=None,
                            turn_complete=True,
                        )
                    )
                ],
                # Turn 2: READ_ALOUD audio + <speak> output_transcription + turn_complete
                [
                    SimpleNamespace(
                        server_content=SimpleNamespace(
                            interrupted=False,
                            input_transcription=None,
                            interim_input_transcription=None,
                            output_transcription=SimpleNamespace(
                                text="<speak>Draft WO-9042 ready for approval.</speak>"
                            ),
                            model_turn=SimpleNamespace(
                                parts=[
                                    SimpleNamespace(
                                        inline_data=SimpleNamespace(
                                            data=b"\x01\x02" * 8, mime_type="audio/pcm;rate=24000"
                                        )
                                    )
                                ]
                            ),
                            turn_complete=True,
                        )
                    )
                ],
            ]

        async def receive(self):
            if not self._turns:
                return
            for msg in self._turns.pop(0):
                yield msg

    adapter = GeminiLiveVoiceAdapter.__new__(GeminiLiveVoiceAdapter)
    adapter._session = _SingleTurnPerCallSession()

    async def _collect() -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        async for ev in adapter.receive_events():
            out.append(ev)
        return out

    events = asyncio.run(_collect())
    types_seen = [e["type"] for e in events]
    assert types_seen.count("turn_complete") == 2
    assert "input_transcript" in types_seen
    assert "audio_chunk" in types_seen
    assert "output_transcript" in types_seen
    assert readback_matches(
        "Draft WO-9042 ready for approval.",
        "<speak>Draft WO-9042 ready for approval.</speak>",
    )


class LateTurnCompleteLiveAdapter(FakeLiveVoiceAdapter):
    """Simulates a stale listening turn_complete arriving right after speak_verbatim starts on Turn 2."""

    async def speak_verbatim(self, text: str) -> None:
        self.spoken_texts.append(text)
        if len(self.spoken_texts) >= 2:
            # Stale turn_complete from prior LISTENING phase before Turn 2's READ_ALOUD audio
            await self._queue.put({"type": "turn_complete"})
        fake_pcm = base64.b64encode(b"\x02\x00" * 16).decode("ascii")
        await self._queue.put({"type": "audio_chunk", "data": fake_pcm, "mime_type": "audio/pcm;rate=24000"})
        await self._queue.put({"type": "output_transcript", "text": text})
        await self._queue.put({"type": "turn_complete"})


def test_m8_d25_two_consecutive_turns_both_produce_audio_and_stale_phrase_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D25 regression: Two consecutive PTT turns both produce spoken audio even if a stale
    LISTENING turn_complete arrives after SPEAKING_VERBATIM starts; stale/non-final confirm
    still never commits.
    """
    monkeypatch.setattr(settings, "enable_voice_commit", True)
    wo_id = "WO-M8-D25"
    sid = "sess-m8-d25"
    _cleanup(work_order_ids=[wo_id], session_ids=[sid])
    turn_counter = {"n": 0}

    async def fake_runner(message: str, session_id: str | None, user_id: str) -> AgentTurnResult:
        turn_counter["n"] += 1
        if turn_counter["n"] == 1:
            draft = draft_work_order(
                machine_id="K-402",
                alarm_code="E-914",
                title="D25 turn 1 draft",
                recommended_option="Option A",
                estimated_recovery_min=35,
                loto_procedure_id="E-12",
                parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
                execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False}],
                sources=["INC-8821", "LOTO-E-12"],
                work_order_id=wo_id,
                session_id=session_id,
            )
            plan = RecoveryPlan(
                machine_id="K-402",
                alarm_code="E-914",
                finding="Matches INC-8821.",
                matched_incident_number=8821,
                recommended_option="Option A",
                estimated_recovery_min=35,
                loto_procedure_id="E-12",
                steps=[ExecutionStep(step=1, instruction="Zero-energy verification (LOTO #E-12)", completed=False)],
                sources=["INC-8821", "LOTO-E-12"],
                draft_work_order_id=draft["work_order_id"],
                requires_human_approval=True,
            )
            return AgentTurnResult(
                session_id=session_id or sid,
                reply=f"Turn 1 reply: K-402 E-914 matches INC-8821. Draft {wo_id} created.",
                plan=plan,
                tool_calls=[ToolCallRecord(name="draft_work_order", response=draft)],
                sources=["INC-8821", "LOTO-E-12"],
                elapsed_ms=80,
            )
        return AgentTurnResult(
            session_id=session_id or sid,
            reply="Turn 2 reply: Step 1 zero energy LOTO E-12, Step 2 extract cartridge.",
            plan=None,
            tool_calls=[],
            sources=["LOTO-E-12"],
            elapsed_ms=70,
        )

    fake_adapter = LateTurnCompleteLiveAdapter(
        scripted_turns=[
            [{"type": "input_transcript", "text": "K-402 alarm E-914", "is_final": True}],
            [{"type": "input_transcript", "text": "Give me full step by step instructions", "is_final": True}],
            [{"type": "input_transcript", "text": f"Confirm {wo_id}", "is_final": False}, {"type": "turn_complete"}],
        ]
    )
    app.dependency_overrides[get_agent_runner] = lambda: fake_runner
    app.dependency_overrides[get_live_voice_adapter_factory] = lambda: (lambda: fake_adapter)
    client = TestClient(app)
    try:
        with client.websocket_connect(f"/api/voice/{sid}?machine_id=K-402") as ws:
            assert ws.receive_json()["type"] == "session_ready"

            # Turn 1 -> produces audio
            ws.send_json({"type": "activity_start"})
            assert ws.receive_json()["type"] == "ptt_started"
            ws.send_json({"type": "activity_end"})
            t1_types: list[str] = []
            while "audio_turn_complete" not in t1_types:
                t1_types.append(ws.receive_json()["type"])
            assert "incident_update" in t1_types
            assert "audio_chunk" in t1_types

            # Turn 2 -> stale listening turn_complete ignored, Turn 2 STILL produces audio!
            ws.send_json({"type": "activity_start"})
            assert ws.receive_json()["type"] == "ptt_started"
            ws.send_json({"type": "activity_end"})
            t2_types: list[str] = []
            while "audio_turn_complete" not in t2_types:
                t2_types.append(ws.receive_json()["type"])
            assert "incident_update" in t2_types
            assert "audio_chunk" in t2_types

            # Turn 3 -> non-final confirmation phrase still does NOT commit
            ws.send_json({"type": "activity_start"})
            assert ws.receive_json()["type"] == "ptt_started"
            ws.send_json({"type": "activity_end"})
            assert ws.receive_json()["type"] == "input_transcript"
            err = ws.receive_json()
            assert err["type"] == "error"
            assert err["code"] == "NO_TRANSCRIPT"

        with SessionLocal() as db:
            wo = db.get(WorkOrder, wo_id)
            assert wo is not None and wo.status == "DRAFT"
            assert db.scalars(select(PartReservation).where(PartReservation.work_order_id == wo_id)).all() == []
    finally:
        app.dependency_overrides.pop(get_agent_runner, None)
        app.dependency_overrides.pop(get_live_voice_adapter_factory, None)
        _cleanup(work_order_ids=[wo_id], session_ids=[sid])


def test_m8_voice_never_approves_by_default_returns_fixed_reply_and_skips_agent() -> None:
    """M8 design change: with enable_voice_commit=False (default), any spoken confirmation
    or approval phrase never commits, never calls the ADK agent, returns the fixed refusal
    in chat and spoken audio, and leaves the work order DRAFT with 0 reservations.
    """
    assert settings.enable_voice_commit is False
    wo_id = "WO-M8-NOAPP"
    sid = "sess-m8-noapp"
    _cleanup(work_order_ids=[wo_id], session_ids=[sid])

    draft_work_order(
        machine_id="K-402",
        alarm_code="E-914",
        title="Voice refusal test draft",
        recommended_option="Option A",
        estimated_recovery_min=35,
        loto_procedure_id="E-12",
        parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
        execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False}],
        sources=["INC-8821", "LOTO-E-12"],
        work_order_id=wo_id,
        session_id=sid,
    )
    with SessionLocal() as db:
        db.add(
            IncidentSession(
                session_id=sid,
                asset_id="K-402",
                alarm_code="E-914",
                state="CONFIRMATION_GATE",
                draft_wo_id=wo_id,
            )
        )
        db.commit()

    agent_calls = {"count": 0}

    async def spy_runner(message: str, session_id: str | None, user_id: str) -> AgentTurnResult:
        agent_calls["count"] += 1
        raise AssertionError("ADK agent must NOT be called for spoken approval/confirmation attempts")

    fake_adapter = FakeLiveVoiceAdapter(
        scripted_turns=[
            [{"type": "input_transcript", "text": f"Confirm {wo_id}", "is_final": True}],
            [{"type": "input_transcript", "text": "yes approve", "is_final": True}],
            [{"type": "input_transcript", "text": f"approve {wo_id}", "is_final": False}, {"type": "turn_complete"}],
        ]
    )
    app.dependency_overrides[get_agent_runner] = lambda: spy_runner
    app.dependency_overrides[get_live_voice_adapter_factory] = lambda: (lambda: fake_adapter)
    client = TestClient(app)
    expected_reply = "I can't approve work orders by voice. Please review the plan and approve on the screen."
    try:
        with client.websocket_connect(f"/api/voice/{sid}?machine_id=K-402") as ws:
            assert ws.receive_json()["type"] == "session_ready"

            for _ in range(3):
                ws.send_json({"type": "activity_start"})
                assert ws.receive_json()["type"] == "ptt_started"
                ws.send_json({"type": "activity_end"})

                seen_types: list[str] = []
                update_ev: dict[str, Any] | None = None
                while "audio_turn_complete" not in seen_types:
                    ev = ws.receive_json()
                    seen_types.append(ev["type"])
                    if ev["type"] == "incident_update":
                        update_ev = ev
                    assert ev["type"] != "voice_confirmation_received"
                assert update_ev is not None
                assert update_ev["reply"] == expected_reply
                assert update_ev["refused_unsafe_action"] is True
                assert "audio_chunk" in seen_types

        assert agent_calls["count"] == 0
        assert fake_adapter.spoken_texts == [expected_reply, expected_reply, expected_reply]

        with SessionLocal() as db:
            wo = db.get(WorkOrder, wo_id)
            assert wo is not None
            assert wo.status == "DRAFT"
            assert wo.approved_at is None
            assert wo.approved_by is None
            assert db.scalars(select(PartReservation).where(PartReservation.work_order_id == wo_id)).all() == []
    finally:
        app.dependency_overrides.pop(get_agent_runner, None)
        app.dependency_overrides.pop(get_live_voice_adapter_factory, None)
        _cleanup(work_order_ids=[wo_id], session_ids=[sid])



def test_noise_transcript_sanitization_and_hallucination_guard() -> None:
    assert sanitize_voice_transcript("  [music] <noise> K-402 alarm E-914 ♪  ") == "K-402 alarm E-914"
    assert sanitize_voice_transcript("[music] (background noise) ♪") == ""

    # Non-Latin / noise-only hallucinations must be rejected
    assert is_likely_noise_hallucination("") is True
    assert is_likely_noise_hallucination("[music] <noise>") is True
    assert is_likely_noise_hallucination("مرحبا") is True
    assert is_likely_noise_hallucination("안녕하세요") is True
    assert is_likely_noise_hallucination("नमस्ते") is True

    # Valid short and normal English utterances must pass
    assert is_likely_noise_hallucination("yes") is False
    assert is_likely_noise_hallucination("K-402") is False
    assert is_likely_noise_hallucination("E-914") is False
    assert is_likely_noise_hallucination("CNC K-402 threw alarm E-914") is False

    hinted_cfg = build_live_connect_config(include_transcription_hints=True)
    assert hinted_cfg.input_audio_transcription is not None
    assert hinted_cfg.input_audio_transcription.language_codes == ["en-US"]
    assert hinted_cfg.input_audio_transcription.custom_vocabulary is not None
    assert "K-402" in hinted_cfg.input_audio_transcription.custom_vocabulary


def test_voice_ws_rejects_non_english_noise_hallucination_without_calling_agent() -> None:
    sid = "m8-test-noise-hallucination"
    _cleanup(session_ids=[sid])
    agent_calls = {"count": 0}

    async def spy_runner(*_args: Any, **_kwargs: Any) -> AgentTurnResult:
        agent_calls["count"] += 1
        raise AssertionError("ADK agent must NOT be called for noise hallucinations")

    fake_adapter = FakeLiveVoiceAdapter(
        scripted_turns=[
            [{"type": "input_transcript", "text": "مرحبا", "is_final": True}],
            [{"type": "input_transcript", "text": "[music] ♪", "is_final": True}],
        ]
    )
    app.dependency_overrides[get_agent_runner] = lambda: spy_runner
    app.dependency_overrides[get_live_voice_adapter_factory] = lambda: (lambda: fake_adapter)
    client = TestClient(app)
    try:
        with client.websocket_connect(f"/api/voice/{sid}?machine_id=K-402") as ws:
            assert ws.receive_json()["type"] == "session_ready"

            # Turn 1: non-Latin noise hallucination -> NOISY_AUDIO
            ws.send_json({"type": "activity_start"})
            assert ws.receive_json()["type"] == "ptt_started"
            ws.send_json({"type": "activity_end"})
            ev1 = ws.receive_json()
            while ev1["type"] == "input_transcript":
                ev1 = ws.receive_json()
            assert ev1["type"] == "error"
            assert ev1["code"] == "NOISY_AUDIO"

            # Turn 2: pure music/noise tag -> NO_TRANSCRIPT
            ws.send_json({"type": "activity_start"})
            assert ws.receive_json()["type"] == "ptt_started"
            ws.send_json({"type": "activity_end"})
            ev2 = ws.receive_json()
            while ev2["type"] == "input_transcript":
                ev2 = ws.receive_json()
            assert ev2["type"] == "error"
            assert ev2["code"] == "NO_TRANSCRIPT"

        assert agent_calls["count"] == 0
        assert fake_adapter.spoken_texts == []
    finally:
        app.dependency_overrides.pop(get_agent_runner, None)
        app.dependency_overrides.pop(get_live_voice_adapter_factory, None)
        _cleanup(session_ids=[sid])
