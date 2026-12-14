"""Async/sync runner for the C.O.R.E. ADK agent with rate-limit backoff and plan extraction."""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import time
import uuid
from typing import Any

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from backend.agents.agent import build_core_agent, root_agent
from backend.agents.schemas import AgentTurnResult, RecoveryPlan, ToolCallRecord
from backend.app.config import settings
from backend.app.services.model_errors import classify_model_error

logger = logging.getLogger(__name__)

APP_NAME = "core_recovery_app"
_JSON_FENCE_RE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)

_session_service = InMemorySessionService()
_runner = Runner(agent=root_agent, app_name=APP_NAME, session_service=_session_service)
_fallback_runner: Runner | None = None
_fallback_runner_key: str = ""
_fallback_model_runners: dict[tuple[str, str], Runner] = {}


def _get_fallback_runner() -> Runner | None:
    """Lazily construct a fallback ADK Runner when GEMINI_FALLBACK_API_KEY is configured."""
    global _fallback_runner, _fallback_runner_key
    keys = settings.gemini_api_keys
    if len(keys) < 2:
        return None
    fallback_key = keys[1]
    if _fallback_runner is None or _fallback_runner_key != fallback_key:
        _fallback_runner = Runner(
            agent=build_core_agent(api_key=fallback_key),
            app_name=APP_NAME,
            session_service=_session_service,
        )
        _fallback_runner_key = fallback_key
    return _fallback_runner


def _get_fallback_model_runners() -> list[tuple[str, Runner]]:
    """Lazily construct ADK Runners for all models in GEMINI_FALLBACK_MODEL across configured API keys."""
    models = settings.gemini_models
    if len(models) < 2:
        return []
    keys = settings.gemini_api_keys or [""]
    result: list[tuple[str, Runner]] = []
    for fallback_model in models[1:]:
        for idx, key in enumerate(keys):
            cache_key = (fallback_model, key)
            runner_obj = _fallback_model_runners.get(cache_key)
            if runner_obj is None:
                runner_obj = Runner(
                    agent=build_core_agent(api_key=key or None, model_name=fallback_model),
                    app_name=APP_NAME,
                    session_service=_session_service,
                )
                _fallback_model_runners[cache_key] = runner_obj
            label = (
                f"fallback-model ({fallback_model})"
                if idx == 0
                else f"fallback-key+model ({fallback_model})"
            )
            result.append((label, runner_obj))
    return result


_RETRY_DELAY_RE = re.compile(r"retry in (\d+(?:\.\d+)?)s", re.IGNORECASE)


def _extract_retry_delay(exc: Exception, attempt: int) -> float:
    match = _RETRY_DELAY_RE.search(str(exc))
    if match:
        return min(65.0, float(match.group(1)) + 2.0)
    return min(45.0, 4.0 * (2**attempt))


def _is_transient_model_error(exc: Exception) -> bool:
    classified = classify_model_error(exc)
    return bool(classified and classified.retryable)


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


def _partition_sources(
    plan: RecoveryPlan | None, tool_calls: list[ToolCallRecord]
) -> tuple[list[str], list[str]]:
    """Separate supporting recommendation sources from ruled-out historical incidents.

    When a plan identifies a matched incident (or cites specific INC-* records),
    other INC-* IDs returned by get_maintenance_history are placed in
    `considered_sources` rather than merged into supporting `sources`.
    """
    matched_inc_id = (
        f"INC-{plan.matched_incident_number}"
        if (plan is not None and plan.matched_incident_number is not None)
        else None
    )
    plan_cited_incidents = {
        s.strip()
        for s in (plan.sources if plan is not None else [])
        if isinstance(s, str) and s.strip().upper().startswith("INC-")
    }

    supporting: list[str] = []
    ruled_out: list[str] = []

    def _classify(src: str, *, from_plan: bool) -> None:
        cleaned = src.strip()
        if not cleaned:
            return
        if cleaned.upper().startswith("INC-"):
            if matched_inc_id is not None:
                if cleaned.upper() == matched_inc_id.upper():
                    supporting.append(cleaned)
                else:
                    ruled_out.append(cleaned)
                return
            if not from_plan and plan_cited_incidents and cleaned not in plan_cited_incidents:
                ruled_out.append(cleaned)
                return
        supporting.append(cleaned)

    if plan is not None:
        for src in plan.sources:
            if isinstance(src, str):
                _classify(src, from_plan=True)

    for call in tool_calls:
        resp = call.response or {}
        if isinstance(resp, dict):
            for src in resp.get("sources", []) or []:
                if isinstance(src, str):
                    _classify(src, from_plan=False)

    supporting_unique = list(dict.fromkeys(supporting))
    supporting_set = set(supporting_unique)
    ruled_out_unique = [s for s in dict.fromkeys(ruled_out) if s not in supporting_set]
    return supporting_unique, ruled_out_unique


def _collect_sources(plan: RecoveryPlan | None, tool_calls: list[ToolCallRecord]) -> list[str]:
    supporting, _ = _partition_sources(plan, tool_calls)
    return supporting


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

    runners_to_try: list[tuple[str, Runner]] = [("primary", _runner)]
    fallback_runner = _get_fallback_runner()
    if fallback_runner is not None:
        runners_to_try.append(("fallback", fallback_runner))
    runners_to_try.extend(_get_fallback_model_runners())

    for runner_idx, (runner_label, active_runner) in enumerate(runners_to_try):
        has_next_runner = runner_idx < len(runners_to_try) - 1
        for attempt in range(max_retries + 1):
            attempt_tool_calls: list[ToolCallRecord] = []
            pending_calls: dict[str, ToolCallRecord] = {}
            text_chunks: list[str] = []
            try:
                async for event in active_runner.run_async(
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
                sources, considered_sources = _partition_sources(plan, tool_calls)
                draft_wo_id = _find_draft_work_order_id(tool_calls)

                if plan is not None:
                    if draft_wo_id and not plan.draft_work_order_id:
                        plan.draft_work_order_id = draft_wo_id
                    if sources:
                        plan.sources = sources
                    plan.considered_sources = considered_sources

                clean_reply = html.unescape(_strip_json_fence(full_text)).strip()
                if not clean_reply and plan is not None:
                    clean_reply = (
                        f"{plan.finding}\n\n"
                        f"Recommended: {plan.recommended_option} "
                        f"(est. {plan.estimated_recovery_min} min, LOTO {plan.loto_procedure_id})."
                    )
                elif not clean_reply:
                    clean_reply = html.unescape(full_text).strip()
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
                classified = classify_model_error(exc)
                if has_next_runner and classified is not None:
                    next_label = runners_to_try[runner_idx + 1][0]
                    logger.warning(
                        "Gemini %s failed (%s); switching to %s.",
                        runner_label,
                        classified.code,
                        next_label,
                    )
                    break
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
