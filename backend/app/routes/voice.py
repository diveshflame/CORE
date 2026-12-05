"""FastAPI WebSocket endpoint for push-to-talk Gemini Live voice relay (M8)."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import re
import uuid
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.routes.incidents import (
    AgentRunnerFn,
    ChatMessage,
    ChatRequest,
    _serialize_work_order_summary,
    _utcnow_iso,
    chat_incident,
    get_agent_runner,
)
from backend.app.services.voice_live import (
    READBACK_MISMATCH_WARNING,
    VOICE_APPROVAL_REFUSAL_TEXT,
    LiveVoiceAdapter,
    VoiceTurnGuard,
    create_live_voice_adapter,
    is_voice_approval_attempt,
    readback_matches,
)
from backend.app.services.work_order_approval import (
    _normalize_phrase,
    commit_work_order_and_reserve,
    expected_confirmation_phrase,
)
from backend.app.services.workflow_state import get_or_create_incident_session, record_audit_event
from backend.db.models import IncidentSession, WorkOrder
from backend.db.session import SessionLocal

router = APIRouter(prefix="/api", tags=["voice"])

LiveAdapterFactory = Callable[[], LiveVoiceAdapter]


def get_live_voice_adapter_factory() -> LiveAdapterFactory:
    """FastAPI dependency returning the LiveVoiceAdapter factory (overridable in tests)."""
    return create_live_voice_adapter


def _classify_live_error(exc: Exception) -> tuple[str, str]:
    text = f"{type(exc).__name__}: {exc}".lower()
    if any(k in text for k in ("429", "quota", "resource_exhausted", "rate limit")):
        return (
            "RATE_LIMIT",
            "Gemini Live API rate limit or quota reached. Use typed input below or try again shortly.",
        )
    if isinstance(exc, asyncio.TimeoutError) or "timeout" in text or "deadline" in text:
        return (
            "TIMEOUT",
            "Voice turn timed out waiting for transcription. Try push-to-talk again or use typed input.",
        )
    return (
        "LIVE_ERROR",
        f"Voice connection error ({type(exc).__name__}). Typed chat fallback remains available.",
    )


_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_HEADING_RE = re.compile(r"(?m)^\s*#{1,6}\s+")
_MD_BULLET_RE = re.compile(r"(?m)^\s*[-*+]\s+")


def _strip_markdown(text: str) -> str:
    """Convert markdown text to clean single-line plain text for spoken read-back."""
    cleaned = _MD_LINK_RE.sub(r"\1", text)
    cleaned = _MD_HEADING_RE.sub("", cleaned)
    cleaned = _MD_BULLET_RE.sub("", cleaned)
    for token in ("**", "__", "`", "*", "#"):
        cleaned = cleaned.replace(token, "")
    return " ".join(cleaned.split()).strip()


def _build_readback_text(
    reply: str,
    draft_wo: dict[str, Any] | None,
    plan: dict[str, Any] | None = None,
) -> str:
    """Build concise plain-text spoken_summary for Gemini Live to read verbatim.

    When a structured recovery plan exists, summarizes machine/alarm, diagnosis,
    recommended action with qualified recovery time, LOTO prerequisite, and DRAFT
    work order status rather than reading the full markdown response.
    """
    if plan and plan.get("recommended_option"):
        parts: list[str] = []
        machine_id = _strip_markdown(str(plan.get("machine_id") or ""))
        alarm_code = _strip_markdown(str(plan.get("alarm_code") or ""))
        if machine_id and alarm_code:
            parts.append(f"Machine {machine_id}, alarm {alarm_code}.")
        elif machine_id:
            parts.append(f"Machine {machine_id}.")

        finding = _strip_markdown(str(plan.get("finding") or ""))
        if finding:
            parts.append(finding if finding.endswith(".") else f"{finding}.")

        rec_opt = _strip_markdown(str(plan.get("recommended_option") or ""))
        est_min = plan.get("estimated_recovery_min")
        matched_inc = plan.get("matched_incident_number")
        if rec_opt:
            if est_min and matched_inc:
                parts.append(
                    f"Recommended action: {rec_opt}, estimated {est_min} minutes based on past incident {matched_inc}."
                )
            elif est_min:
                parts.append(f"Recommended action: {rec_opt}, estimated {est_min} minutes.")
            else:
                parts.append(f"Recommended action: {rec_opt}.")

        loto_id = _strip_markdown(str(plan.get("loto_procedure_id") or ""))
        if loto_id:
            parts.append(f"Complete LOTO procedure {loto_id} before starting work.")

        clean = " ".join(parts).strip()
    else:
        clean = _strip_markdown(reply)
        if len(clean) > 420:
            clean = clean[:417].rstrip() + "..."

    if draft_wo and draft_wo.get("status") == "DRAFT" and draft_wo.get("id"):
        wo_id = draft_wo["id"]
        if wo_id not in clean:
            clean = f"{clean} Draft work order {wo_id} is staged for review."
        if settings.enable_voice_commit:
            clean = f"{clean} Say Confirm {wo_id} or click Approve in the dashboard to reserve parts."
        else:
            clean = f"{clean} Please review the plan and approve on the screen to reserve parts."
    return clean


@router.websocket("/voice/{session_id}")
async def voice_session_ws(
    websocket: WebSocket,
    session_id: str,
    machine_id: str | None = None,
    technician: str = "M. Vasquez (Lead technician)",
    runner_fn: AgentRunnerFn = Depends(get_agent_runner),
    adapter_factory: LiveAdapterFactory = Depends(get_live_voice_adapter_factory),
) -> None:
    """Bidirectional push-to-talk WebSocket proxying audio to Gemini Live (verbatim relay only).

    Safety guarantees:
    - Live model has tools=[] and never answers independently; backend ADK agent produces answers.
    - Voice commit requires finalized user input transcription, PTT turn, prior DRAFT read-back,
      DRAFT status, and commits exclusively through M7.1 commit_work_order_and_reserve.
    - Every connect/reconnect starts a fresh VoiceTurnGuard so stale phrases are never replayed.
    """
    await websocket.accept()
    sid = session_id.strip() or f"inc-{uuid.uuid4().hex[:8]}"
    guard = VoiceTurnGuard()
    active_tokens: dict[str, str] = {}

    # Restore or create PostgreSQL checkpoint without replaying any old turns/phrases
    with SessionLocal() as db:
        record = get_or_create_incident_session(db, sid, asset_id=machine_id)
        draft_wo = _serialize_work_order_summary(db, record.draft_wo_id)
        resumed = bool(record.messages)
        initial_payload = {
            "type": "session_ready",
            "session_id": sid,
            "connection_id": guard.connection_id,
            "model": settings.gemini_live_model,
            "resumed": resumed,
            "messages": record.messages or [],
            "plan": record.plan,
            "sources": record.sources or [],
            "draft_work_order": draft_wo,
        }
    await websocket.send_json(initial_payload)

    # Per-PTT-turn transcript state (reset on every new PTT turn)
    turn_transcript_parts: list[str] = []
    accumulated_input_parts: list[str] = []
    spoken_output_parts: list[str] = []
    turn_has_final_input = False
    transcript_ready = asyncio.Event()
    live_error_box: list[Exception] = []

    try:
        adapter = adapter_factory()
        async with adapter:

            async def _receive_from_live() -> None:
                nonlocal turn_has_final_input
                try:
                    async for ev in adapter.receive_events():
                        ev_type = ev.get("type")

                        if ev_type == "input_transcript":
                            text = str(ev.get("text", "")).strip()
                            is_final = bool(ev.get("is_final", False))
                            if text:
                                accumulated_input_parts.append(text)
                                if is_final:
                                    turn_transcript_parts.append(text)
                                    turn_has_final_input = True
                                await websocket.send_json(
                                    {
                                        "type": "input_transcript",
                                        "text": text,
                                        "is_final": is_final,
                                    }
                                )
                                if is_final and not guard.ptt_active:
                                    transcript_ready.set()
                            continue

                        if ev_type == "listen_turn_complete":
                            if not guard.ptt_active and (turn_transcript_parts or accumulated_input_parts):
                                transcript_ready.set()
                            continue

                        if ev_type == "interrupted":
                            if guard.phase == "SPEAKING_VERBATIM" and guard.readback_output_seen:
                                guard.finish_verbatim_readback()
                                await websocket.send_json({"type": "interrupted"})
                            continue

                        # STRICT ENFORCEMENT (Correction #2):
                        # Drop ALL unsolicited Live model audio/text when not in SPEAKING_VERBATIM!
                        # Never treat output_transcript or model text as user input.
                        if not guard.should_forward_live_audio():
                            if ev_type == "turn_complete" and not guard.ptt_active and (
                                turn_transcript_parts or accumulated_input_parts
                            ):
                                transcript_ready.set()
                            continue

                        if ev_type == "audio_chunk":
                            guard.mark_readback_output_seen()
                            await websocket.send_json(
                                {
                                    "type": "audio_chunk",
                                    "data": ev["data"],
                                    "mime_type": ev.get("mime_type", "audio/pcm;rate=24000"),
                                }
                            )
                        elif ev_type == "output_transcript":
                            guard.mark_readback_output_seen()
                            out_text = str(ev.get("text", "")).strip()
                            if out_text:
                                spoken_output_parts.append(out_text)
                            await websocket.send_json(
                                {
                                    "type": "output_transcript",
                                    "text": ev.get("text", ""),
                                }
                            )
                        elif ev_type == "turn_complete":
                            # D25: Ignore a stale turn_complete from the prior LISTENING phase
                            # that arrives after SPEAKING_VERBATIM started but before READ_ALOUD output.
                            if not guard.readback_output_seen:
                                continue
                            expected_text = guard.expected_readback_text
                            spoken_text = " ".join(spoken_output_parts).strip()
                            spoken_output_parts.clear()
                            if expected_text and spoken_text and not readback_matches(expected_text, spoken_text):
                                with SessionLocal() as audit_db:
                                    record_audit_event(
                                        audit_db,
                                        "VOICE_READBACK_MISMATCH",
                                        session_id=sid,
                                        work_order_id=guard.draft_readback_delivered_wo_id,
                                        actor="GEMINI_LIVE",
                                        auth_mode="VOICE_RELAY",
                                        outcome="WARNING",
                                        details={
                                            "expected": expected_text,
                                            "spoken": spoken_text,
                                        },
                                    )
                                    audit_db.commit()
                                await websocket.send_json(
                                    {
                                        "type": "readback_mismatch",
                                        "warning": READBACK_MISMATCH_WARNING,
                                        "expected": expected_text,
                                        "spoken": spoken_text,
                                    }
                                )
                            guard.finish_verbatim_readback()
                            await websocket.send_json({"type": "audio_turn_complete"})
                except asyncio.CancelledError:
                    return
                except Exception as exc:
                    live_error_box.append(exc)
                    transcript_ready.set()

            live_task = asyncio.create_task(_receive_from_live())
            try:
                while True:
                    if live_error_box:
                        raise live_error_box[0]

                    raw_msg = await websocket.receive_json()
                    msg_type = raw_msg.get("type")

                    if msg_type == "activity_start":
                        if guard.phase == "SPEAKING_VERBATIM":
                            guard.interrupt()
                            spoken_output_parts.clear()
                            await websocket.send_json({"type": "interrupted"})
                        turn_transcript_parts.clear()
                        accumulated_input_parts.clear()
                        spoken_output_parts.clear()
                        turn_has_final_input = False
                        transcript_ready.clear()
                        turn_id = guard.begin_ptt_turn()
                        await adapter.send_activity_start()
                        await websocket.send_json({"type": "ptt_started", "turn_id": turn_id})

                    elif msg_type == "audio_chunk":
                        if guard.ptt_active and raw_msg.get("data"):
                            pcm_bytes = base64.b64decode(raw_msg["data"])
                            if pcm_bytes:
                                await adapter.send_audio_pcm16k(pcm_bytes)

                    elif msg_type == "interrupt":
                        guard.interrupt()
                        cancel_fn = getattr(adapter, "cancel_readback", None)
                        if callable(cancel_fn):
                            await cancel_fn()
                        await websocket.send_json({"type": "interrupted"})

                    elif msg_type == "activity_end":
                        if not guard.ptt_active:
                            continue
                        turn_id = guard.end_ptt_turn()
                        await adapter.send_activity_end()

                        # Wait for finalized input transcript or turn_complete (short 3.0s fallback timeout)
                        if not turn_has_final_input:
                            with contextlib.suppress(asyncio.TimeoutError):
                                await asyncio.wait_for(transcript_ready.wait(), timeout=3.0)

                        if live_error_box:
                            raise live_error_box[0]

                        has_explicit_final = bool(turn_transcript_parts) and turn_has_final_input
                        candidate_transcript = " ".join(
                            turn_transcript_parts if has_explicit_final else accumulated_input_parts
                        ).strip()

                        if not candidate_transcript:
                            guard.phase = "IDLE"
                            await websocket.send_json(
                                {
                                    "type": "error",
                                    "code": "NO_TRANSCRIPT",
                                    "message": "No finalized speech transcript detected. Hold Space to try again or use typed input.",
                                }
                            )
                            continue

                        await _handle_finalized_ptt_turn(
                            websocket=websocket,
                            adapter=adapter,
                            guard=guard,
                            active_tokens=active_tokens,
                            session_id=sid,
                            machine_id=machine_id,
                            technician=technician,
                            final_transcript=candidate_transcript,
                            is_final_input=has_explicit_final,
                            turn_id=turn_id,
                            runner_fn=runner_fn,
                        )
            finally:
                live_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await live_task

    except WebSocketDisconnect:
        return
    except Exception as exc:
        code, message = _classify_live_error(exc)
        with contextlib.suppress(Exception):
            await websocket.send_json({"type": "error", "code": code, "message": message})
            await websocket.close(code=1011)


async def _handle_finalized_ptt_turn(
    *,
    websocket: WebSocket,
    adapter: LiveVoiceAdapter,
    guard: VoiceTurnGuard,
    active_tokens: dict[str, str],
    session_id: str,
    machine_id: str | None,
    technician: str,
    final_transcript: str,
    is_final_input: bool,
    turn_id: int,
    runner_fn: AgentRunnerFn,
) -> None:
    """Process one PTT user input transcript through either M7.1 commit gate or ADK agent.

    Spoken commit strictly requires `is_final_input=True` (commit guard is never loosened).
    Only the normal question path may use an accumulated (non-finalized) user input transcript.
    """
    with SessionLocal() as db:
        session_record = db.get(IncidentSession, session_id)
        active_wo_id = session_record.draft_wo_id if session_record else None
        active_wo = db.get(WorkOrder, active_wo_id) if active_wo_id else None
        active_wo_status = active_wo.status if active_wo else None

        # DESIGN CHANGE (M8): Voice never approves by default (enable_voice_commit=False).
        # Intercept confirmation/approval utterances before the ADK agent or commit service.
        if not settings.enable_voice_commit and is_voice_approval_attempt(final_transcript, active_wo_id):
            if session_record is not None:
                msgs = list(session_record.messages or [])
                msgs.append(
                    ChatMessage(
                        role="user",
                        sender=technician,
                        text=final_transcript,
                        timestamp=_utcnow_iso(),
                    ).model_dump()
                )
                msgs.append(
                    ChatMessage(
                        role="agent",
                        sender="C.O.R.E.",
                        text=VOICE_APPROVAL_REFUSAL_TEXT,
                        timestamp=_utcnow_iso(),
                    ).model_dump()
                )
                session_record.messages = [*msgs]
                db.commit()
                db.refresh(session_record)

            wo_summary = _serialize_work_order_summary(db, active_wo_id)
            await websocket.send_json(
                {
                    "type": "incident_update",
                    "session_id": session_id,
                    "started_at": (
                        session_record.started_at.isoformat()
                        if session_record and session_record.started_at
                        else _utcnow_iso()
                    ),
                    "reply": VOICE_APPROVAL_REFUSAL_TEXT,
                    "needs_clarification": False,
                    "refused_unsafe_action": True,
                    "elapsed_ms": 0,
                    "messages": session_record.messages if session_record else [
                        ChatMessage(role="user", sender=technician, text=final_transcript, timestamp=_utcnow_iso()).model_dump(),
                        ChatMessage(role="agent", sender="C.O.R.E.", text=VOICE_APPROVAL_REFUSAL_TEXT, timestamp=_utcnow_iso()).model_dump(),
                    ],
                    "plan": session_record.plan if session_record else None,
                    "sources": (session_record.sources or []) if session_record else [],
                    "tool_calls": (session_record.tool_calls or []) if session_record else [],
                    "machine": None,
                    "alarm": None,
                    "draft_work_order": wo_summary,
                }
            )
            guard.begin_verbatim_readback(expected_text=VOICE_APPROVAL_REFUSAL_TEXT)
            await adapter.speak_verbatim(VOICE_APPROVAL_REFUSAL_TEXT)
            return

        # Feature-flagged legacy voice commit path (disabled by default: enable_voice_commit=False)
        if settings.enable_voice_commit:
            # Never treat an unfinalized confirmation phrase as a commit OR as a normal question
            if (
                not is_final_input
                and active_wo_id
                and active_wo_status == "DRAFT"
                and _normalize_phrase(final_transcript) == _normalize_phrase(expected_confirmation_phrase(active_wo_id))
            ):
                guard.phase = "IDLE"
                await websocket.send_json(
                    {
                        "type": "error",
                        "code": "NO_TRANSCRIPT",
                        "message": "No finalized speech transcript detected for confirmation. Hold Space to repeat or click Approve.",
                    }
                )
                return

            can_commit, _reason = guard.should_attempt_voice_commit(
                transcript=final_transcript,
                transcript_source="input_transcription",
                is_final=is_final_input,
                is_ptt_turn=True,
                turn_id=turn_id,
                origin_connection_id=guard.connection_id,
                active_wo_id=active_wo_id,
                active_wo_status=active_wo_status,
            )

            if can_commit and active_wo_id:
                token = active_tokens.get(active_wo_id)
                if not token:
                    # Reconnect safety: plaintext one-time token is never persisted/replayed across connections
                    guard.phase = "IDLE"
                    await websocket.send_json(
                        {
                            "type": "error",
                            "code": "TOKEN_REQUIRED",
                            "message": (
                                f"Voice token for {active_wo_id} is not active on this connection. "
                                "Use the Approve & reserve parts button in the dashboard."
                            ),
                        }
                    )
                    return

                try:
                    commit_result = commit_work_order_and_reserve(
                        draft_wo_id=active_wo_id,
                        auth_mode="SPOKEN_TOKEN",
                        token=token,
                        spoken_phrase=final_transcript,
                        approved_by=technician,
                        session_id=session_id,
                        session=db,
                    )
                except (LookupError, ValueError) as exc:
                    guard.phase = "IDLE"
                    await websocket.send_json(
                        {
                            "type": "error",
                            "code": "COMMIT_REJECTED",
                            "message": str(exc),
                        }
                    )
                    return

                guard.mark_committed(turn_id)
                active_tokens.pop(active_wo_id, None)
                wo_summary = _serialize_work_order_summary(db, active_wo_id)
                res_count = len(commit_result.get("reservations", []))
                confirm_text = (
                    f"Voice confirmation received. Work order {active_wo_id} is now approved and "
                    f"{res_count} part reservation(s) have been created in inventory."
                )

                if session_record is not None:
                    msgs = list(session_record.messages or [])
                    msgs.append(
                        ChatMessage(
                            role="user",
                            sender=technician,
                            text=final_transcript,
                            timestamp=_utcnow_iso(),
                        ).model_dump()
                    )
                    msgs.append(
                        ChatMessage(
                            role="agent",
                            sender="C.O.R.E.",
                            text=confirm_text,
                            timestamp=_utcnow_iso(),
                        ).model_dump()
                    )
                    session_record.messages = [*msgs]
                    db.commit()
                    db.refresh(session_record)

                await websocket.send_json(
                    {
                        "type": "voice_confirmation_received",
                        "work_order_id": active_wo_id,
                        "spoken_phrase": final_transcript,
                        "status": "APPROVED",
                        "work_order": wo_summary,
                        "reservations": commit_result.get("reservations", []),
                        "messages": session_record.messages if session_record else [],
                    }
                )
                guard.begin_verbatim_readback(expected_text=confirm_text)
                await adapter.speak_verbatim(confirm_text)
                return

    # Normal breakdown / follow-up turn -> run backend ADK agent (DRAFT-only!)
    with SessionLocal() as db:
        prior_record = db.get(IncidentSession, session_id)
        prior_plan = prior_record.plan if prior_record is not None else None
        chat_response = await chat_incident(
            payload=ChatRequest(
                message=final_transcript,
                session_id=session_id,
                machine_id=machine_id,
                technician=technician,
            ),
            db=db,
            runner_fn=runner_fn,
        )

    draft_wo = chat_response.get("draft_work_order")
    issued_token = chat_response.get("confirmation_token")
    if draft_wo and draft_wo.get("status") == "DRAFT" and issued_token:
        active_tokens[draft_wo["id"]] = issued_token

    # Never expose raw confirmation_token over the browser WebSocket payload
    safe_response = {k: v for k, v in chat_response.items() if k != "confirmation_token"}
    await websocket.send_json({"type": "incident_update", **safe_response})

    new_plan = chat_response.get("plan")
    plan_updated = new_plan is not None and new_plan != prior_plan
    readback_text = _build_readback_text(
        chat_response.get("reply", ""),
        draft_wo if plan_updated else None,
        plan=new_plan if plan_updated else None,
    )
    if readback_text:
        draft_wo_id = draft_wo["id"] if (draft_wo and draft_wo.get("status") == "DRAFT") else None
        guard.begin_verbatim_readback(draft_wo_id=draft_wo_id, expected_text=readback_text)
        await adapter.speak_verbatim(readback_text)
    else:
        guard.phase = "IDLE"
