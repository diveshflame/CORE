"""Agent tool: draft a maintenance work order (DRAFT status ONLY; never approves or reserves parts)."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from backend.app.services.work_order_approval import issue_confirmation_token
from backend.app.services.workflow_state import record_audit_event
from backend.db.models import Machine, WorkOrder
from backend.db.session import SessionLocal


class DraftPartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    part_number: str = Field(min_length=1)
    quantity: int = Field(ge=1, default=1)
    name: str | None = None
    in_stock: bool | None = None
    available_quantity: int | None = None
    warehouse_location: str | None = None
    is_alternate: bool | None = None
    approval_ref: str | None = None


class DraftExecutionStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step: int | None = Field(default=None, ge=1)
    instruction: str = Field(min_length=1)
    tool: str | None = None
    torque_nm: int | float | None = None
    completed: bool = False


def _generate_work_order_id(session, machine_id: str, alarm_code: str) -> str:
    """Use WO-9042 for K-402 / E-914 when unused or awaiting revision (CHANGES_REQUESTED)."""
    if machine_id == "K-402" and alarm_code == "E-914":
        existing_demo = session.get(WorkOrder, "WO-9042")
        if existing_demo is None or existing_demo.status == "CHANGES_REQUESTED":
            return "WO-9042"
    while True:
        candidate = f"WO-{uuid.uuid4().hex[:6].upper()}"
        if session.get(WorkOrder, candidate) is None:
            return candidate


def draft_work_order(
    machine_id: str,
    alarm_code: str,
    title: str,
    recommended_option: str,
    estimated_recovery_min: int,
    loto_procedure_id: str,
    parts_requested: list[dict[str, Any]],
    execution_steps: list[dict[str, Any]],
    sources: list[str],
    priority: str = "P1",
    assignee: str | None = "M. Vasquez (#4091)",
    work_order_id: str | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:
    """Create a DRAFT work order for human review and issue a one-time confirmation token.

    Strict schemas (extra keys are forbidden):
    - parts_requested item keys: part_number (required str), quantity (int >= 1),
      and optional name, in_stock, available_quantity, warehouse_location, is_alternate, approval_ref.
    - execution_steps item keys: instruction (required str), optional step (int >= 1),
      tool (str | None), torque_nm (number | None), completed (bool).

    Safety rule: This tool ONLY creates work orders in DRAFT status. It NEVER approves
    work orders and NEVER reserves parts in inventory. Commit happens exclusively
    through the backend-controlled confirmation/UI approval endpoint.
    """
    cleaned_sources = [str(s).strip() for s in sources if str(s).strip()]
    if not cleaned_sources:
        raise ValueError("Every drafted work order must include at least one source reference.")

    validated_parts = [DraftPartRequest.model_validate(item).model_dump() for item in parts_requested]
    validated_steps = []
    for idx, item in enumerate(execution_steps, start=1):
        step_model = DraftExecutionStep.model_validate(item)
        step_dict = step_model.model_dump()
        if step_dict["step"] is None:
            step_dict["step"] = idx
        validated_steps.append(step_dict)

    norm_machine = machine_id.strip().upper()
    norm_alarm = alarm_code.strip().upper()

    with SessionLocal() as session:
        if session.get(Machine, norm_machine) is None:
            raise ValueError(f"Unknown machine_id '{norm_machine}'. Cannot draft work order.")

        wo_id = (
            work_order_id.strip().upper()
            if work_order_id
            else _generate_work_order_id(session, norm_machine, norm_alarm)
        )
        existing = session.get(WorkOrder, wo_id)
        is_revision = False
        prior_notes: str | None = None

        if existing is not None:
            if existing.status != "CHANGES_REQUESTED":
                raise ValueError(f"Work order '{wo_id}' already exists.")
            is_revision = True
            prior_notes = existing.review_notes
            wo = existing
            wo.machine_id = norm_machine
            wo.alarm_code = norm_alarm
            wo.title = title.strip()
            wo.priority = priority.strip().upper()
            wo.status = "DRAFT"
            wo.assignee = assignee
            wo.recommended_option = recommended_option.strip()
            wo.estimated_recovery_min = int(estimated_recovery_min)
            wo.loto_procedure_id = loto_procedure_id.strip().upper()
            wo.parts_requested = validated_parts
            wo.execution_steps = validated_steps
            wo.sources = cleaned_sources
            wo.approved_at = None
            wo.approved_by = None
        else:
            # Hard safety rule: status is ALWAYS "DRAFT", approved_at and approved_by are ALWAYS None.
            # No PartReservation rows are created here.
            wo = WorkOrder(
                id=wo_id,
                machine_id=norm_machine,
                alarm_code=norm_alarm,
                title=title.strip(),
                priority=priority.strip().upper(),
                status="DRAFT",
                assignee=assignee,
                recommended_option=recommended_option.strip(),
                estimated_recovery_min=int(estimated_recovery_min),
                loto_procedure_id=loto_procedure_id.strip().upper(),
                parts_requested=validated_parts,
                execution_steps=validated_steps,
                sources=cleaned_sources,
                approved_at=None,
                approved_by=None,
            )
            session.add(wo)
        session.flush()

        raw_token, token_record = issue_confirmation_token(
            session,
            wo.id,
            session_id=session_id,
        )
        record_audit_event(
            session,
            "DRAFT_REVISED" if is_revision else "DRAFT_CREATED",
            session_id=session_id,
            work_order_id=wo.id,
            actor="C.O.R.E. Agent",
            auth_mode="AGENT_DRAFT",
            outcome="SUCCESS",
            details={
                "machine_id": wo.machine_id,
                "alarm_code": wo.alarm_code,
                "loto_procedure_id": wo.loto_procedure_id,
                "parts_count": len(wo.parts_requested),
                "sources_count": len(wo.sources),
                **({"previous_status": "CHANGES_REQUESTED", "review_notes": prior_notes} if is_revision else {}),
            },
        )
        session.commit()
        session.refresh(wo)

    return {
        "work_order_id": wo.id,
        "draft_wo_id": wo.id,
        "machine_id": wo.machine_id,
        "alarm_code": wo.alarm_code,
        "title": wo.title,
        "priority": wo.priority,
        "status": wo.status,
        "revised": is_revision,
        "review_notes": wo.review_notes,
        "assignee": wo.assignee,
        "recommended_option": wo.recommended_option,
        "estimated_recovery_min": wo.estimated_recovery_min,
        "loto_procedure_id": wo.loto_procedure_id,
        "parts_requested": wo.parts_requested,
        "execution_steps": wo.execution_steps,
        "sources": wo.sources,
        "parts_reserved": False,
        "requires_human_approval": True,
        "confirmation_token": raw_token,
        "expected_confirmation_phrase": token_record.expected_phrase,
        "token_expires_at": token_record.expires_at.isoformat(),
        "created_at": wo.created_at.isoformat(),
    }
