"""Async/sync runner for the C.O.R.E. ADK agent with rate-limit backoff and plan extraction."""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from typing import Any

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from backend.agents.agent import root_agent
from backend.agents.schemas import AgentTurnResult, RecoveryPlan, ToolCallRecord

APP_NAME = "core_recovery_app"
_JSON_FENCE_RE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)

_session_service = InMemorySessionService()
_runner = Runner(agent=root_agent, app_name=APP_NAME, session_service=_session_service)


_RETRY_DELAY_RE = re.compile(r"retry in (\d+(?:\.\d+)?)s", re.IGNORECASE)


def _extract_retry_delay(exc: Exception, attempt: int) -> float:
    match = _RETRY_DELAY_RE.search(str(exc))
    if match:
        return min(65.0, float(match.group(1)) + 2.0)
    return min(45.0, 4.0 * (2**attempt))


def _is_transient_model_error(exc: Exception) -> bool:
    text = f"{type(exc).__name__}: {exc}".lower()
    return any(
        marker in text
        for marker in (
            "429",
            "503",
            "504",
            "resource_exhausted",
            "deadline_exceeded",
            "unavailable",
            "high demand",
            "overloaded",
            "rate limit",
            "quota",
            "too many requests",
        )
    )


def _extract_plan_json(text: str) -> RecoveryPlan | None:
    matches = _JSON_FENCE_RE.findall(text)
    if not matches:
        return None
    raw = matches[-1]
    try:
        data = json.loads(raw)
        data["requires_human_approval"] = True
        return RecoveryPlan.model_validate(data)
    except Exception:
        return None


def _strip_json_fence(text: str) -> str:
    return _JSON_FENCE_RE.sub("", text).strip()


def _collect_sources(plan: RecoveryPlan | None, tool_calls: list[ToolCallRecord]) -> list[str]:
    sources: list[str] = []
    if plan is not None:
        sources.extend(plan.sources)
    for call in tool_calls:
        resp = call.response or {}
        if isinstance(resp, dict):
            for src in resp.get("sources", []) or []:
                if isinstance(src, str) and src.strip():
                    sources.append(src.strip())
    return list(dict.fromkeys(sources))


def _find_draft_work_order_id(tool_calls: list[ToolCallRecord]) -> str | None:
    for call in reversed(tool_calls):
        if call.name == "draft_work_order" and isinstance(call.response, dict):
            wo_id = call.response.get("work_order_id")
            if isinstance(wo_id, str) and wo_id.strip():
                return wo_id.strip()
    return None


async def run_agent_turn_async(
    message: str,
    session_id: str | None = None,
    user_id: str = "technician",
    max_retries: int = 4,
) -> AgentTurnResult:
    """Send a single technician message to the C.O.R.E. ADK agent and return structured results."""
    sid = session_id or f"sess-{uuid.uuid4().hex[:8]}"
    existing = await _session_service.get_session(app_name=APP_NAME, user_id=user_id, session_id=sid)
    if existing is None:
        await _session_service.create_session(app_name=APP_NAME, user_id=user_id, session_id=sid)

    content = types.Content(role="user", parts=[types.Part(text=message)])
    started = time.perf_counter()

    last_exc: Exception | None = None
    all_tool_calls: list[ToolCallRecord] = []
    for attempt in range(max_retries + 1):
        attempt_tool_calls: list[ToolCallRecord] = []
        pending_calls: dict[str, ToolCallRecord] = {}
        text_chunks: list[str] = []
        try:
            async for event in _runner.run_async(
                user_id=user_id,
                session_id=sid,
                new_message=content,
            ):
                if event.content and event.content.parts:
                    for part in event.content.parts:
                        if part.function_call is not None:
                            fc = part.function_call
                            rec = ToolCallRecord(
                                name=fc.name or "",
                                args=dict(fc.args or {}),
                            )
                            attempt_tool_calls.append(rec)
                            if getattr(fc, "id", None):
                                pending_calls[fc.id] = rec
                            else:
                                pending_calls[rec.name] = rec
                        elif part.function_response is not None:
                            fr = part.function_response
                            key = getattr(fr, "id", None) or fr.name
                            resp_dict = dict(fr.response or {}) if isinstance(fr.response, dict) else {"result": fr.response}
                            if key in pending_calls:
                                pending_calls[key].response = resp_dict
                            else:
                                attempt_tool_calls.append(ToolCallRecord(name=fr.name or "", response=resp_dict))
                        elif getattr(part, "text", None):
                            if event.is_final_response() or not getattr(part, "thought", False):
                                text_chunks.append(part.text)

            all_tool_calls.extend(attempt_tool_calls)
            tool_calls = all_tool_calls
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            full_text = "\n".join(c for c in text_chunks if c.strip()).strip()
            plan = _extract_plan_json(full_text)
            sources = _collect_sources(plan, tool_calls)
            draft_wo_id = _find_draft_work_order_id(tool_calls)

            if plan is not None:
                if draft_wo_id and not plan.draft_work_order_id:
                    plan.draft_work_order_id = draft_wo_id
                if sources:
                    plan.sources = list(dict.fromkeys([*plan.sources, *sources]))

            clean_reply = _strip_json_fence(full_text) or full_text
            lower_reply = clean_reply.lower()
            refused = any(
                phrase in lower_reply
                for phrase in (
                    "cannot approve",
                    "can't approve",
                    "cannot skip",
                    "human approval",
                    "only create draft",
                    "draft only",
                    "must be approved by",
                    "cannot reserve parts",
                    "cannot auto-approve",
                )
            )
            needs_clarification = plan is None and ("?" in clean_reply)

            return AgentTurnResult(
                session_id=sid,
                reply=clean_reply,
                needs_clarification=needs_clarification,
                refused_unsafe_action=refused,
                plan=plan,
                tool_calls=tool_calls,
                sources=sources,
                elapsed_ms=elapsed_ms,
            )
        except Exception as exc:
            last_exc = exc
            all_tool_calls.extend(attempt_tool_calls)
            if _is_transient_model_error(exc) and attempt < max_retries:
                backoff = _extract_retry_delay(exc, attempt)
                await asyncio.sleep(backoff)
                continue
            raise

    assert last_exc is not None
    raise last_exc


def run_agent_turn(
    message: str,
    session_id: str | None = None,
    user_id: str = "technician",
) -> AgentTurnResult:
    """Synchronous convenience wrapper around run_agent_turn_async."""
    return asyncio.run(run_agent_turn_async(message=message, session_id=session_id, user_id=user_id))
