"""Incident chat, recovery plan, sources, and machine telemetry endpoints."""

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
from backend.db.models import Alarm, InventoryPart, Machine, WorkOrder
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
    machine_id: str | None = None
    alarm_code: str | None = None
    messages: list[ChatMessage] = Field(default_factory=list)
    plan: RecoveryPlan | None = None
    sources: list[str] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    draft_work_order_id: str | None = None


# In-memory session store for prototype dashboard state
_SESSIONS: dict[str, IncidentSessionState] = {}


def get_agent_runner() -> AgentRunnerFn:
    """FastAPI dependency returning the ADK agent runner (overridable in unit tests)."""
    return run_agent_turn_async


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _serialize_machine_with_alarm(db: Session, machine_id: str, alarm_code: str | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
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
    }


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    session_id: str | None = None
    machine_id: str | None = None
    technician: str = "M. Vasquez (Lead technician)"


class ToggleStepRequest(BaseModel):
    completed: bool


@router.get("/machines")
def list_machines(db: Session = Depends(get_db)) -> dict[str, Any]:
    machines = db.scalars(select(Machine).order_by(Machine.id)).all()
    items = []
    for m in machines:
        m_data, a_data = _serialize_machine_with_alarm(db, m.id)
        items.append({"machine": m_data, "active_alarm": a_data})
    return {"machines": items}


@router.get("/machines/{machine_id}")
def get_machine_context(machine_id: str, alarm_code: str | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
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
    state = _SESSIONS.get(sid)
    if state is None:
        state = IncidentSessionState(
            session_id=sid,
            started_at=_utcnow_iso(),
            machine_id=payload.machine_id.upper() if payload.machine_id else None,
        )
        _SESSIONS[sid] = state

    state.messages.append(
        ChatMessage(
            role="user",
            sender=payload.technician,
            text=payload.message.strip(),
            timestamp=_utcnow_iso(),
        )
    )

    result = await runner_fn(payload.message.strip(), sid, payload.technician)

    state.messages.append(
        ChatMessage(
            role="agent",
            sender="C.O.R.E.",
            text=result.reply,
            timestamp=_utcnow_iso(),
        )
    )
    if result.tool_calls:
        state.tool_calls.extend(result.tool_calls)
    if result.sources:
        state.sources = list(dict.fromkeys([*state.sources, *result.sources]))
    if result.plan is not None:
        state.plan = result.plan
        state.machine_id = result.plan.machine_id.upper()
        state.alarm_code = result.plan.alarm_code.upper()
        if result.plan.draft_work_order_id:
            state.draft_work_order_id = result.plan.draft_work_order_id

    machine_data, alarm_data = (
        _serialize_machine_with_alarm(db, state.machine_id, state.alarm_code)
        if state.machine_id
        else (None, None)
    )
    draft_wo = _serialize_work_order_summary(db, state.draft_work_order_id)

    return {
        "session_id": sid,
        "started_at": state.started_at,
        "reply": result.reply,
        "needs_clarification": result.needs_clarification,
        "refused_unsafe_action": result.refused_unsafe_action,
        "elapsed_ms": result.elapsed_ms,
        "messages": [m.model_dump() for m in state.messages],
        "plan": state.plan.model_dump() if state.plan else None,
        "sources": state.sources,
        "tool_calls": [tc.model_dump() for tc in state.tool_calls],
        "machine": machine_data,
        "alarm": alarm_data,
        "draft_work_order": draft_wo,
    }


@router.get("/incidents/{session_id}")
def get_incident_session(session_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    state = _SESSIONS.get(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Incident session '{session_id}' not found.")

    machine_data, alarm_data = (
        _serialize_machine_with_alarm(db, state.machine_id, state.alarm_code)
        if state.machine_id
        else (None, None)
    )
    draft_wo = _serialize_work_order_summary(db, state.draft_work_order_id)
    return {
        "session_id": state.session_id,
        "started_at": state.started_at,
        "messages": [m.model_dump() for m in state.messages],
        "plan": state.plan.model_dump() if state.plan else None,
        "sources": state.sources,
        "tool_calls": [tc.model_dump() for tc in state.tool_calls],
        "machine": machine_data,
        "alarm": alarm_data,
        "draft_work_order": draft_wo,
    }


@router.get("/incidents/{session_id}/plan")
def get_incident_plan(session_id: str) -> dict[str, Any]:
    state = _SESSIONS.get(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Incident session '{session_id}' not found.")
    return {
        "session_id": state.session_id,
        "plan": state.plan.model_dump() if state.plan else None,
        "sources": state.sources,
        "draft_work_order_id": state.draft_work_order_id,
    }


@router.post("/incidents/{session_id}/steps/{step_number}")
def update_incident_step(session_id: str, step_number: int, payload: ToggleStepRequest) -> dict[str, Any]:
    state = _SESSIONS.get(session_id)
    if state is None or state.plan is None:
        raise HTTPException(status_code=404, detail=f"No active plan for session '{session_id}'.")
    for step in state.plan.steps:
        if step.step == step_number:
            step.completed = payload.completed
            return {"session_id": session_id, "step": step.model_dump(), "plan": state.plan.model_dump()}
    raise HTTPException(status_code=404, detail=f"Step {step_number} not found.")
