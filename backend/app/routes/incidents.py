"""Incident chat, persistent workflow checkpoints, recovery plan, sources, and telemetry endpoints."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agents.runner import run_agent_turn_async
from backend.agents.schemas import AgentTurnResult, RecoveryPlan, ToolCallRecord
from backend.app.services.work_order_approval import expected_confirmation_phrase, issue_confirmation_token
from backend.app.services.workflow_state import (
    WorkflowState,
    enforce_plan_citations,
    get_or_create_incident_session,
    record_audit_event,
    transition_session_state,
)
from backend.db.models import Alarm, ConfirmationToken, IncidentSession, InventoryPart, Machine, WorkOrder
from backend.db.session import get_db

router = APIRouter(prefix="/api", tags=["incidents"])

AgentRunnerFn = Callable[[str, str | None, str], Awaitable[AgentTurnResult]]


class ChatMessage(BaseModel):
    role: str
    sender: str
    text: str
    timestamp: str


class IncidentSessionState(BaseModel):
    session_id: str
    started_at: str
    state: str = WorkflowState.IDLE.value
    machine_id: str | None = None
    alarm_code: str | None = None
    loto_acknowledged: bool = False
    messages: list[ChatMessage] = Field(default_factory=list)
    plan: RecoveryPlan | None = None
    sources: list[str] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    draft_work_order_id: str | None = None


# Retained for backwards compatibility with existing M6 tests; PostgreSQL (`incident_sessions`) is the durable store.
_SESSIONS: dict[str, IncidentSessionState] = {}


def get_agent_runner() -> AgentRunnerFn:
    """FastAPI dependency returning the ADK agent runner (overridable in unit tests)."""
    return run_agent_turn_async


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _serialize_machine_with_alarm(
    db: Session, machine_id: str, alarm_code: str | None = None
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    machine = db.get(Machine, machine_id.strip().upper())
    if machine is None:
        return None, None

    alarm: Alarm | None = None
    if alarm_code:
        alarm = db.scalar(
            select(Alarm).where(
                Alarm.machine_id == machine.id,
                Alarm.alarm_code == alarm_code.strip().upper(),
            )
        )
    if alarm is None:
        alarm = db.scalar(
            select(Alarm).where(Alarm.machine_id == machine.id, Alarm.is_active.is_(True))
        )
    if alarm is None:
        alarm = db.scalar(select(Alarm).where(Alarm.machine_id == machine.id))

    machine_data = {
        "id": machine.id,
        "name": machine.name,
        "machine_type": machine.machine_type,
        "model": machine.model,
        "location": machine.location,
        "status": machine.status,
        "downtime_cost_per_min": machine.downtime_cost_per_min,
        "loto_procedure_id": machine.loto_procedure_id,
        "spindle_specs": machine.spindle_specs,
    }
    alarm_data = None
    if alarm is not None:
        alarm_data = {
            "alarm_code": alarm.alarm_code,
            "machine_id": alarm.machine_id,
            "title": alarm.title,
            "description": alarm.description,
            "severity": alarm.severity,
            "loto_procedure_id": alarm.loto_procedure_id,
            "is_active": alarm.is_active,
            "sensor_readings": alarm.sensor_readings,
        }
    return machine_data, alarm_data


def _serialize_work_order_summary(db: Session, work_order_id: str | None) -> dict[str, Any] | None:
    if not work_order_id:
        return None
    wo = db.get(WorkOrder, work_order_id)
    if wo is None:
        return None
    parts_enriched: list[dict[str, Any]] = []
    for item in wo.parts_requested:
        part_num = str(item.get("part_number", "")).upper()
        part = db.get(InventoryPart, part_num)
        parts_enriched.append(
            {
                "part_number": part_num,
                "name": part.name if part else part_num,
                "quantity": int(item.get("quantity", 1)),
                "quantity_in_stock": part.quantity_in_stock if part else 0,
                "quantity_reserved": part.quantity_reserved if part else 0,
                "available_quantity": max(0, part.quantity_in_stock - part.quantity_reserved) if part else 0,
                "warehouse_location": part.warehouse_location if part else None,
            }
        )
    active_token = db.scalar(
        select(ConfirmationToken).where(
            ConfirmationToken.draft_wo_id == wo.id,
            ConfirmationToken.status == "ACTIVE",
        )
    )
    return {
        "id": wo.id,
        "machine_id": wo.machine_id,
        "alarm_code": wo.alarm_code,
        "title": wo.title,
        "priority": wo.priority,
        "status": wo.status,
        "assignee": wo.assignee,
        "recommended_option": wo.recommended_option,
        "estimated_recovery_min": wo.estimated_recovery_min,
        "loto_procedure_id": wo.loto_procedure_id,
        "parts_requested": parts_enriched,
        "execution_steps": wo.execution_steps,
        "sources": wo.sources,
        "created_at": wo.created_at.isoformat(),
        "approved_at": wo.approved_at.isoformat() if wo.approved_at else None,
        "approved_by": wo.approved_by,
        "expected_confirmation_phrase": expected_confirmation_phrase(wo.id),
        "has_active_confirmation_token": active_token is not None,
    }


def _db_to_state(record: IncidentSession) -> IncidentSessionState:
    return IncidentSessionState(
        session_id=record.session_id,
        started_at=record.started_at.isoformat(),
        state=record.state,
        machine_id=record.asset_id,
        alarm_code=record.alarm_code,
        loto_acknowledged=record.loto_acknowledged,
        messages=[ChatMessage.model_validate(m) for m in (record.messages or [])],
        plan=RecoveryPlan.model_validate(record.plan) if record.plan else None,
        sources=list(record.sources or []),
        tool_calls=[ToolCallRecord.model_validate(tc) for tc in (record.tool_calls or [])],
        draft_work_order_id=record.draft_wo_id,
    )


def _extract_confirmation_token(tool_calls: list[ToolCallRecord]) -> str | None:
    for tc in reversed(tool_calls):
        if tc.name in ("draft_work_order", "create_draft_work_order") and isinstance(tc.response, dict):
            tok = tc.response.get("confirmation_token")
            if isinstance(tok, str) and tok.strip():
                return tok.strip()
    return None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    session_id: str | None = None
    machine_id: str | None = None
    technician: str = "M. Vasquez (Lead technician)"


class ToggleStepRequest(BaseModel):
    completed: bool


class LotoAckRequest(BaseModel):
    acknowledged_by: str = Field(min_length=1)
    loto_procedure_id: str = Field(min_length=1)


@router.get("/machines")
def list_machines(db: Session = Depends(get_db)) -> dict[str, Any]:
    machines = db.scalars(select(Machine).order_by(Machine.id)).all()
    items = []
    for m in machines:
        m_data, a_data = _serialize_machine_with_alarm(db, m.id)
        items.append({"machine": m_data, "active_alarm": a_data})
    return {"machines": items}


@router.get("/machines/{machine_id}")
def get_machine_context(
    machine_id: str, alarm_code: str | None = None, db: Session = Depends(get_db)
) -> dict[str, Any]:
    machine_data, alarm_data = _serialize_machine_with_alarm(db, machine_id, alarm_code)
    if machine_data is None:
        raise HTTPException(status_code=404, detail=f"Machine '{machine_id}' not found.")
    return {"machine": machine_data, "alarm": alarm_data}


@router.post("/incidents/chat")
async def chat_incident(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    runner_fn: AgentRunnerFn = Depends(get_agent_runner),
) -> dict[str, Any]:
    sid = payload.session_id or f"inc-{uuid.uuid4().hex[:8]}"
    record = get_or_create_incident_session(
        db,
        sid,
        asset_id=payload.machine_id,
    )

    if record.state == WorkflowState.IDLE.value:
        transition_session_state(db, record, WorkflowState.INPUT, actor=payload.technician)

    user_msg = ChatMessage(
        role="user",
        sender=payload.technician,
        text=payload.message.strip(),
        timestamp=_utcnow_iso(),
    )
    messages = list(record.messages or [])
    messages.append(user_msg.model_dump())
    record.messages = messages
    db.commit()

    result = await runner_fn(payload.message.strip(), sid, payload.technician)

    agent_msg = ChatMessage(
        role="agent",
        sender="C.O.R.E.",
        text=result.reply,
        timestamp=_utcnow_iso(),
    )
    # Assign a fresh list object so SQLAlchemy always marks the JSON column dirty
    record.messages = [*messages, agent_msg.model_dump()]

    existing_tcs = list(record.tool_calls or [])
    if result.tool_calls:
        record.tool_calls = [*existing_tcs, *(tc.model_dump() for tc in result.tool_calls)]
    else:
        record.tool_calls = existing_tcs

    merged_sources = list(dict.fromkeys([*(record.sources or []), *(result.sources or [])]))
    record.sources = merged_sources

    issued_token = _extract_confirmation_token(result.tool_calls)
    insufficient_evidence = False

    if result.needs_clarification or (result.plan is None and not result.tool_calls):
        if record.state in (WorkflowState.INPUT.value, WorkflowState.CLARIFYING_CONTEXT.value, WorkflowState.PLAN_SYNTHESIS.value):
            transition_session_state(
                db,
                record,
                WorkflowState.CLARIFYING_CONTEXT,
                actor="C.O.R.E.",
                details={"reason": "missing_required_context"},
            )
    elif result.plan is not None:
        citation_check = enforce_plan_citations(list(dict.fromkeys([*result.plan.sources, *merged_sources])))
        if not citation_check["sufficient_evidence"]:
            insufficient_evidence = True
        else:
            record.asset_id = result.plan.machine_id.upper()
            record.alarm_code = result.plan.alarm_code.upper()
            record.plan = result.plan.model_dump()
            record.sources = citation_check["sources"]

            if record.state in (WorkflowState.INPUT.value, WorkflowState.CLARIFYING_CONTEXT.value):
                transition_session_state(db, record, WorkflowState.PARALLEL_RETRIEVAL, actor="C.O.R.E.")
            if record.state == WorkflowState.PARALLEL_RETRIEVAL.value:
                transition_session_state(db, record, WorkflowState.PLAN_SYNTHESIS, actor="C.O.R.E.")

            if result.plan.draft_work_order_id:
                record.draft_wo_id = result.plan.draft_work_order_id.upper()
                # Ensure an active one-time confirmation token exists for this draft
                active_tok = db.scalar(
                    select(ConfirmationToken).where(
                        ConfirmationToken.draft_wo_id == record.draft_wo_id,
                        ConfirmationToken.status == "ACTIVE",
                    )
                )
                if active_tok is None and db.get(WorkOrder, record.draft_wo_id) is not None:
                    issued_token, _ = issue_confirmation_token(
                        db, record.draft_wo_id, session_id=sid
                    )
                if record.state == WorkflowState.PLAN_SYNTHESIS.value:
                    transition_session_state(
                        db,
                        record,
                        WorkflowState.DRAFT_STAGED,
                        actor="C.O.R.E.",
                        details={"draft_wo_id": record.draft_wo_id},
                    )
                if record.state == WorkflowState.DRAFT_STAGED.value:
                    transition_session_state(
                        db,
                        record,
                        WorkflowState.CONFIRMATION_GATE,
                        actor="C.O.R.E.",
                        details={"draft_wo_id": record.draft_wo_id},
                    )

    db.commit()
    db.refresh(record)

    state_obj = _db_to_state(record)
    _SESSIONS[sid] = state_obj

    machine_data, alarm_data = (
        _serialize_machine_with_alarm(db, state_obj.machine_id, state_obj.alarm_code)
        if state_obj.machine_id
        else (None, None)
    )
    draft_wo = _serialize_work_order_summary(db, state_obj.draft_work_order_id)

    return {
        "session_id": sid,
        "started_at": state_obj.started_at,
        "state": state_obj.state,
        "loto_acknowledged": state_obj.loto_acknowledged,
        "insufficient_evidence": insufficient_evidence,
        "reply": result.reply,
        "needs_clarification": result.needs_clarification,
        "refused_unsafe_action": result.refused_unsafe_action,
        "elapsed_ms": result.elapsed_ms,
        "messages": [m.model_dump() for m in state_obj.messages],
        "plan": state_obj.plan.model_dump() if state_obj.plan else None,
        "sources": state_obj.sources,
        "tool_calls": [tc.model_dump() for tc in state_obj.tool_calls],
        "machine": machine_data,
        "alarm": alarm_data,
        "draft_work_order": draft_wo,
        "confirmation_token": issued_token,
        "expected_confirmation_phrase": (
            expected_confirmation_phrase(state_obj.draft_work_order_id)
            if state_obj.draft_work_order_id
            else None
        ),
    }


@router.get("/incidents/{session_id}")
def get_incident_session(session_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    record = db.get(IncidentSession, session_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Incident session '{session_id}' not found.")

    state_obj = _db_to_state(record)
    _SESSIONS[session_id] = state_obj

    machine_data, alarm_data = (
        _serialize_machine_with_alarm(db, state_obj.machine_id, state_obj.alarm_code)
        if state_obj.machine_id
        else (None, None)
    )
    draft_wo = _serialize_work_order_summary(db, state_obj.draft_work_order_id)
    return {
        "session_id": state_obj.session_id,
        "started_at": state_obj.started_at,
        "state": state_obj.state,
        "loto_acknowledged": state_obj.loto_acknowledged,
        "messages": [m.model_dump() for m in state_obj.messages],
        "plan": state_obj.plan.model_dump() if state_obj.plan else None,
        "sources": state_obj.sources,
        "tool_calls": [tc.model_dump() for tc in state_obj.tool_calls],
        "machine": machine_data,
        "alarm": alarm_data,
        "draft_work_order": draft_wo,
    }


@router.get("/incidents/{session_id}/plan")
def get_incident_plan(session_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    record = db.get(IncidentSession, session_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Incident session '{session_id}' not found.")
    return {
        "session_id": record.session_id,
        "state": record.state,
        "plan": record.plan,
        "sources": record.sources or [],
        "draft_work_order_id": record.draft_wo_id,
    }


@router.post("/incidents/{session_id}/steps/{step_number}")
def update_incident_step(
    session_id: str,
    step_number: int,
    payload: ToggleStepRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    record = db.get(IncidentSession, session_id)
    if record is None or not record.plan:
        raise HTTPException(status_code=404, detail=f"No active plan for session '{session_id}'.")

    plan_dict = dict(record.plan)
    steps = [dict(s) for s in plan_dict.get("steps", [])]
    updated_step = None
    for step in steps:
        if int(step.get("step", -1)) == step_number:
            step["completed"] = payload.completed
            updated_step = step
            break

    if updated_step is None:
        raise HTTPException(status_code=404, detail=f"Step {step_number} not found.")

    plan_dict["steps"] = steps
    record.plan = plan_dict
    db.commit()
    db.refresh(record)
    _SESSIONS[session_id] = _db_to_state(record)

    return {
        "session_id": session_id,
        "step": updated_step,
        "plan": record.plan,
        "safety_note": "Dashboard checklist tick is a workflow aid and not proof of physical zero-energy verification.",
    }


@router.post("/incidents/{session_id}/loto-ack")
def acknowledge_loto_prerequisite(
    session_id: str,
    payload: LotoAckRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Record explicit technician acknowledgement of the LOTO prerequisite in the workflow."""
    record = db.get(IncidentSession, session_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Incident session '{session_id}' not found.")

    record.loto_acknowledged = True
    record_audit_event(
        db,
        "LOTO_ACKNOWLEDGED",
        session_id=session_id,
        work_order_id=record.draft_wo_id,
        actor=payload.acknowledged_by.strip(),
        auth_mode="UI_APPROVAL",
        outcome="SUCCESS",
        details={
            "loto_procedure_id": payload.loto_procedure_id.strip().upper(),
            "disclaimer": "Workflow acknowledgement only; not physical zero-energy interlock proof.",
        },
    )
    db.commit()
    db.refresh(record)
    return {
        "session_id": session_id,
        "loto_acknowledged": record.loto_acknowledged,
        "loto_procedure_id": payload.loto_procedure_id.strip().upper(),
        "safety_note": "Workflow acknowledgement recorded; physical zero-energy verification must still be performed on the machine.",
    }
