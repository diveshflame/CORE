"""Incident chat, persistent workflow checkpoints, recovery plan, sources, and telemetry endpoints."""

from __future__ import annotations

import logging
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
from backend.app.services.model_errors import classify_model_error
from backend.app.services.work_order_approval import expected_confirmation_phrase, issue_confirmation_token
from backend.app.services.workflow_state import (
    WorkflowState,
    enforce_plan_citations,
    get_or_create_incident_session,
    record_audit_event,
    transition_session_state,
)
from backend.db.models import (
    Alarm,
    ApprovedAlternate,
    ConfirmationToken,
    IncidentSession,
    InventoryPart,
    Machine,
    MaintenanceIncident,
    Supplier,
    WorkOrder,
)
from backend.db.session import get_db
from backend.tools.draft_work_order import draft_work_order
from backend.tools.retrieval import get_retriever

router = APIRouter(prefix="/api", tags=["incidents"])
logger = logging.getLogger(__name__)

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
        "review_notes": wo.review_notes,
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


class SelectOptionRequest(BaseModel):
    option_name: str = Field(min_length=1)
    summary: str = ""
    estimated_recovery_min: int = Field(ge=1)
    alarm_code: str = Field(min_length=1)
    loto_procedure_id: str = Field(min_length=1)
    parts_requested: list[dict[str, Any]] = Field(default_factory=list)
    execution_steps: list[dict[str, Any]] = Field(default_factory=list)
    sources: list[str] = Field(min_length=1)
    session_id: str | None = None
    assignee: str | None = "M. Vasquez (#4091)"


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
    norm_machine = machine_data["id"]
    latest_wo = db.scalar(
        select(WorkOrder)
        .where(WorkOrder.machine_id == norm_machine)
        .order_by(WorkOrder.created_at.desc())
    )
    latest_session = db.scalar(
        select(IncidentSession)
        .where(IncidentSession.asset_id == norm_machine)
        .order_by(IncidentSession.started_at.desc())
    )
    incident_started_at: str | None = None
    if latest_wo is not None and latest_wo.created_at is not None:
        incident_started_at = latest_wo.created_at.isoformat()
    elif latest_session is not None and latest_session.started_at is not None:
        incident_started_at = latest_session.started_at.isoformat()
    return {
        "machine": machine_data,
        "alarm": alarm_data,
        "incident_started_at": incident_started_at,
    }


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

    try:
        result = await runner_fn(payload.message.strip(), sid, payload.technician)
    except HTTPException:
        raise
    except Exception as exc:
        classified = classify_model_error(exc)
        if classified is not None:
            logger.warning("Gemini API error during chat_incident (%s): %s", classified.code, exc)
            headers = (
                {"Retry-After": str(classified.retry_after_sec)}
                if classified.retry_after_sec
                else None
            )
            raise HTTPException(
                status_code=classified.status_code,
                detail=classified.message,
                headers=headers,
            ) from exc
        raise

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


def _find_loto_step_number(steps: list[dict[str, Any]]) -> int | None:
    if not steps:
        return None
    for step in steps:
        instr = str(step.get("instruction", "")).lower()
        if "loto" in instr or "zero-energy" in instr or "zero energy" in instr:
            return int(step.get("step", 1))
    return int(steps[0].get("step", 1))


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
    target_step = next((s for s in steps if int(s.get("step", -1)) == step_number), None)
    if target_step is None:
        raise HTTPException(status_code=404, detail=f"Step {step_number} not found.")

    loto_step_num = _find_loto_step_number(steps)
    if payload.completed and loto_step_num is not None and step_number > loto_step_num:
        loto_step = next((s for s in steps if int(s.get("step", -1)) == loto_step_num), None)
        if loto_step is not None and not bool(loto_step.get("completed", False)):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Step {loto_step_num} (LOTO / zero-energy verification) must be completed "
                    f"before ticking Step {step_number}."
                ),
            )

    target_step["completed"] = payload.completed
    # Unticking an earlier step re-locks and clears all later steps
    if not payload.completed:
        for step in steps:
            if int(step.get("step", -1)) > step_number:
                step["completed"] = False

    plan_dict["steps"] = steps
    record.plan = plan_dict
    if record.draft_wo_id:
        linked_wo = db.get(WorkOrder, record.draft_wo_id)
        if linked_wo is not None:
            linked_wo.execution_steps = [*steps]
    db.commit()
    db.refresh(record)
    _SESSIONS[session_id] = _db_to_state(record)

    return {
        "session_id": session_id,
        "step": target_step,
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


@router.get("/sources/{source_id}")
def get_source_detail(source_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return grounded title and relevant passage for a cited source ID (D6)."""
    raw_id = source_id.strip()
    norm = raw_id.upper()

    # 1. Past maintenance incident (INC-8821)
    if norm.startswith("INC-"):
        num_str = norm.removeprefix("INC-")
        if num_str.isdigit():
            inc = db.scalar(
                select(MaintenanceIncident).where(MaintenanceIncident.incident_number == int(num_str))
            )
            if inc is not None:
                parts_list = ", ".join(inc.parts_used) if inc.parts_used else "None"
                passage = (
                    f"Symptoms: {inc.symptoms}\n"
                    f"Root cause: {inc.root_cause}\n"
                    f"Resolution: {inc.resolution}\n"
                    f"Parts used: {parts_list} · LOTO: {inc.loto_procedure_id} · "
                    f"Recovery time: {inc.recovery_time_min} min (Technician: {inc.technician})"
                )
                return {
                    "source_id": raw_id,
                    "kind": "Maintenance History",
                    "title": f"Past Incident #{inc.incident_number} — {inc.machine_id} / Alarm {inc.alarm_code}",
                    "passage": passage,
                    "location": f"Occurred {inc.occurred_at.date().isoformat()}",
                }

    # 2. Inventory record (INV-SKF-7014)
    if norm.startswith("INV-"):
        part_num = norm.removeprefix("INV-")
        part = db.get(InventoryPart, part_num)
        if part is not None:
            avail = max(0, part.quantity_in_stock - part.quantity_reserved)
            passage = (
                f"{part.name} ({part.part_number}): {avail} available "
                f"({part.quantity_in_stock} in stock, {part.quantity_reserved} reserved) "
                f"at {part.warehouse_location}. Unit cost: ${part.unit_cost_usd:,.2f}."
            )
            return {
                "source_id": raw_id,
                "kind": "Inventory",
                "title": f"Inventory Record — {part.part_number} ({part.name})",
                "passage": passage,
                "location": part.warehouse_location,
            }

    # 3. Engineering-approved alternate (ENG-ALT-2025-14)
    if norm.startswith("ENG-ALT-"):
        alt = db.scalar(
            select(ApprovedAlternate).where(ApprovedAlternate.approval_ref == norm)
        )
        if alt is not None:
            alt_part = db.get(InventoryPart, alt.alternate_part_number)
            stock_info = ""
            if alt_part is not None:
                avail = max(0, alt_part.quantity_in_stock - alt_part.quantity_reserved)
                stock_info = f" Alternate stock: {avail} available at {alt_part.warehouse_location}."
            passage = (
                f"Primary part {alt.primary_part_number} -> Approved alternate {alt.alternate_part_number}. "
                f"Notes: {alt.compatibility_notes}.{stock_info}"
            )
            return {
                "source_id": raw_id,
                "kind": "Approved Alternate",
                "title": f"Engineering Approval {alt.approval_ref}",
                "passage": passage,
                "location": alt_part.warehouse_location if alt_part else "Engineering Registry",
            }

    # 4. Supplier record (SUP-...)
    if norm.startswith("SUP-"):
        sup = db.get(Supplier, norm)
        if sup is not None:
            passage = (
                f"Supplier {sup.name} ({sup.id}) — Standard lead time: {sup.standard_lead_time_days}d, "
                f"Expedited lead time: {sup.expedited_lead_time_hours}h. Contact: {sup.contact_email}."
            )
            return {
                "source_id": raw_id,
                "kind": "Supplier",
                "title": f"Supplier Record — {sup.name}",
                "passage": passage,
                "location": sup.id,
            }

    # 5. Manuals / Safety SOPs (MAN-*, LOTO-*, SOP-*)
    if norm.startswith(("MAN-", "LOTO-", "SOP-")):
        retriever = get_retriever()
        query_terms = raw_id.replace("-", " ")
        if norm.startswith("LOTO-"):
            query_terms = f"LOTO {norm.removeprefix('LOTO-')} zero energy verification"
        elif norm.startswith("MAN-K402-E914"):
            query_terms = "Alarm E-914 K-402 spindle overcurrent"
        elif norm.startswith("SOP-BRG-7014"):
            query_terms = "SOP-BRG-7014 SKF-7014 bearing replacement"

        passages = retriever.search(query_terms, top_k=1)
        if passages and passages[0].score > 0:
            top = passages[0]
            return {
                "source_id": raw_id,
                "kind": "Safety SOP" if norm.startswith("LOTO-") else ("SOP" if norm.startswith("SOP-") else "Manual"),
                "title": f"{top.title} ({top.source_id}, p. {top.page})",
                "passage": top.content,
                "location": f"{top.source_id} · Page {top.page}",
            }

    raise HTTPException(status_code=404, detail=f"Source '{source_id}' not found in plant records or manuals.")


@router.post("/incidents/{machine_id}/select-option")
def select_recovery_option(
    machine_id: str,
    payload: SelectOptionRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a new DRAFT work order for an alternative compared recovery option (D19).

    Strictly DRAFT-only: never approves the work order and never reserves inventory parts.
    """
    norm_machine = machine_id.strip().upper()
    if db.get(Machine, norm_machine) is None:
        raise HTTPException(status_code=404, detail=f"Machine '{machine_id}' not found.")

    steps_to_store = payload.execution_steps or [
        {"step": 1, "instruction": f"Zero-energy verification (LOTO #{payload.loto_procedure_id})", "completed": False},
        {"step": 2, "instruction": f"Execute {payload.option_name}", "completed": False},
    ]

    try:
        draft_result = draft_work_order(
            machine_id=norm_machine,
            alarm_code=payload.alarm_code,
            title=f"{norm_machine} — {payload.option_name}",
            recommended_option=payload.option_name,
            estimated_recovery_min=payload.estimated_recovery_min,
            loto_procedure_id=payload.loto_procedure_id,
            parts_requested=payload.parts_requested,
            execution_steps=steps_to_store,
            sources=payload.sources,
            assignee=payload.assignee,
            session_id=payload.session_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    new_wo_id = draft_result["work_order_id"]

    if payload.session_id:
        session_record = db.get(IncidentSession, payload.session_id)
        if session_record is not None:
            session_record.draft_wo_id = new_wo_id
            if session_record.plan:
                updated_plan = dict(session_record.plan)
                updated_plan["recommended_option"] = payload.option_name
                updated_plan["estimated_recovery_min"] = payload.estimated_recovery_min
                updated_plan["draft_work_order_id"] = new_wo_id
                if isinstance(updated_plan.get("options_compared"), list):
                    updated_plan["options_compared"] = [
                        {
                            **opt,
                            "recommended": opt.get("name") == payload.option_name,
                        }
                        for opt in updated_plan["options_compared"]
                    ]
                session_record.plan = updated_plan
            db.commit()

    wo_summary = _serialize_work_order_summary(db, new_wo_id)
    return {
        "work_order_id": new_wo_id,
        "status": "DRAFT",
        "confirmation_token": draft_result.get("confirmation_token"),
        "work_order": wo_summary,
    }
