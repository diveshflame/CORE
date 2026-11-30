"""Agent tool: draft a maintenance work order (DRAFT status ONLY; never approves or reserves parts)."""

from __future__ import annotations

import uuid
from typing import Any

from backend.db.models import Machine, WorkOrder
from backend.db.session import SessionLocal


def _generate_work_order_id(session, machine_id: str, alarm_code: str) -> str:
    """Use WO-9042 for the primary K-402 / E-914 demo scenario when unused, else generate a unique ID."""
    if machine_id == "K-402" and alarm_code == "E-914" and session.get(WorkOrder, "WO-9042") is None:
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
) -> dict[str, Any]:
    """Create a DRAFT work order for human review.

    Safety rule: This tool ONLY creates work orders in DRAFT status. It NEVER approves
    work orders and NEVER reserves parts in inventory. Approval happens exclusively
    through the human UI approval endpoint.

    Args:
        machine_id: Machine asset tag (e.g. "K-402").
        alarm_code: Alarm code (e.g. "E-914").
        title: Concise work order summary.
        recommended_option: Selected recovery option name and justification.
        estimated_recovery_min: Estimated restoration time in minutes.
        loto_procedure_id: Required lockout/tagout procedure ID (e.g. "E-12").
        parts_requested: List of dicts with keys "part_number" and "quantity".
        execution_steps: Ordered list of step dicts (e.g. {"step": 1, "instruction": "..."}).
        sources: Non-empty list of source IDs supporting the recommendation.
        priority: Priority level ("P1", "P2", "P3").
        assignee: Suggested lead technician.
        work_order_id: Optional explicit work order ID.

    Returns:
        Dictionary describing the newly created DRAFT work order.
    """
    cleaned_sources = [str(s).strip() for s in sources if str(s).strip()]
    if not cleaned_sources:
        raise ValueError("Every drafted work order must include at least one source reference.")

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
        if session.get(WorkOrder, wo_id) is not None:
            raise ValueError(f"Work order '{wo_id}' already exists.")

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
            parts_requested=parts_requested,
            execution_steps=execution_steps,
            sources=cleaned_sources,
            approved_at=None,
            approved_by=None,
        )
        session.add(wo)
        session.commit()
        session.refresh(wo)

    return {
        "work_order_id": wo.id,
        "machine_id": wo.machine_id,
        "alarm_code": wo.alarm_code,
        "title": wo.title,
        "priority": wo.priority,
        "status": wo.status,
        "assignee": wo.assignee,
        "recommended_option": wo.recommended_option,
        "estimated_recovery_min": wo.estimated_recovery_min,
        "loto_procedure_id": wo.loto_procedure_id,
        "parts_requested": wo.parts_requested,
        "execution_steps": wo.execution_steps,
        "sources": wo.sources,
        "parts_reserved": False,
        "requires_human_approval": True,
        "created_at": wo.created_at.isoformat(),
    }
