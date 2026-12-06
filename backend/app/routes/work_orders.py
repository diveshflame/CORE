"""Work order listing, inspection, change request, audit, and hardened human approval endpoints.

CRITICAL SAFETY BOUNDARY:
`POST /api/work-orders/{work_order_id}/approve` and `POST /api/work-orders/{work_order_id}/commit`
are the ONLY paths that commit a DRAFT work order and reserve parts in inventory.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.services.auth import get_optional_session_user

from backend.app.services.work_order_approval import (
    approve_work_order,
    commit_work_order_and_reserve,
    expected_confirmation_phrase,
)
from backend.app.services.workflow_state import (
    WorkflowState,
    record_audit_event,
    transition_session_state,
)
from backend.db.models import (
    AuditEvent,
    ConfirmationToken,
    IncidentSession,
    InventoryPart,
    PartReservation,
    WorkOrder,
)
from backend.db.session import get_db

router = APIRouter(prefix="/api/work-orders", tags=["work-orders"])


class ApproveWorkOrderRequest(BaseModel):
    approved_by: str = Field(min_length=1, description="Authorized human approver name and ID.")
    token: str | None = Field(default=None, description="Optional one-time confirmation token.")
    session_id: str | None = Field(default=None, description="Optional linked incident session ID.")


class CommitWorkOrderRequest(BaseModel):
    auth_mode: str = Field(description="Authorization mode: SPOKEN_TOKEN or UI_APPROVAL.")
    token: str | None = Field(default=None, description="One-time confirmation token issued with DRAFT.")
    spoken_phrase: str | None = Field(default=None, description="Exact spoken confirmation phrase (e.g. 'Confirm WO-9042').")
    approved_by: str | None = Field(default=None, description="Human approver identity.")
    session_id: str | None = Field(default=None, description="Optional linked incident session ID.")
    require_loto_ack: bool = Field(default=False, description="Enforce LOTO workflow acknowledgement before commit.")


class RequestChangesPayload(BaseModel):
    requested_by: str = Field(default="M. Vasquez (#4091)")
    comment: str = Field(default="Requested plan revision before approval.")
    session_id: str | None = Field(default=None)


class ToggleWorkOrderStepRequest(BaseModel):
    completed: bool


def _find_loto_step_number(steps: list[dict[str, Any]]) -> int | None:
    if not steps:
        return None
    for step in steps:
        instr = str(step.get("instruction", "")).lower()
        if "loto" in instr or "zero-energy" in instr or "zero energy" in instr:
            return int(step.get("step", 1))
    return int(steps[0].get("step", 1))


def _serialize_work_order(db: Session, wo: WorkOrder) -> dict[str, Any]:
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

    reservations = db.scalars(
        select(PartReservation).where(PartReservation.work_order_id == wo.id)
    ).all()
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
        "reservations": [
            {
                "id": r.id,
                "part_number": r.part_number,
                "quantity": r.quantity,
                "status": r.status,
                "reserved_by": r.reserved_by,
                "reserved_at": r.reserved_at.isoformat(),
            }
            for r in reservations
        ],
    }


@router.get("")
def list_work_orders(
    status: str | None = None,
    machine_id: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(WorkOrder).order_by(WorkOrder.created_at.desc())
    if status:
        stmt = stmt.where(WorkOrder.status == status.strip().upper())
    if machine_id:
        stmt = stmt.where(WorkOrder.machine_id == machine_id.strip().upper())
    rows = db.scalars(stmt).all()
    return {
        "count": len(rows),
        "work_orders": [_serialize_work_order(db, wo) for wo in rows],
    }


@router.get("/{work_order_id}")
def get_work_order(work_order_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    wo = db.get(WorkOrder, work_order_id.strip().upper())
    if wo is None:
        raise HTTPException(status_code=404, detail=f"Work order '{work_order_id}' not found.")
    return _serialize_work_order(db, wo)


@router.get("/{work_order_id}/audit")
def list_work_order_audit_events(work_order_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    norm_id = work_order_id.strip().upper()
    events = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.work_order_id == norm_id)
        .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
    ).all()
    return {
        "work_order_id": norm_id,
        "count": len(events),
        "events": [
            {
                "id": ev.id,
                "event_type": ev.event_type,
                "session_id": ev.session_id,
                "work_order_id": ev.work_order_id,
                "actor": ev.actor,
                "auth_mode": ev.auth_mode,
                "outcome": ev.outcome,
                "details": ev.details,
                "created_at": ev.created_at.isoformat(),
            }
            for ev in events
        ],
    }


@router.post("/{work_order_id}/approve")
def approve_work_order_endpoint(
    work_order_id: str,
    payload: ApproveWorkOrderRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Explicit UI human approval gate routed through the shared atomic commit service."""
    session_user = get_optional_session_user(request)
    if settings.auth_required:
        if session_user is None:
            raise HTTPException(
                status_code=401,
                detail="Authentication required to approve work orders.",
            )
        if not session_user.can_approve:
            raise HTTPException(
                status_code=403,
                detail="Only a Shift Supervisor can approve work orders.",
            )
    effective_approver = (
        session_user.display_name
        if (settings.auth_required and session_user is not None)
        else payload.approved_by
    )
    try:
        approval_result = approve_work_order(
            work_order_id=work_order_id,
            approved_by=effective_approver,
            token=payload.token,
            session_id=payload.session_id,
            session=db,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    wo = db.get(WorkOrder, approval_result["work_order_id"])
    assert wo is not None
    return {
        **approval_result,
        "work_order": _serialize_work_order(db, wo),
    }


@router.post("/{work_order_id}/commit")
def commit_work_order_endpoint(
    work_order_id: str,
    payload: CommitWorkOrderRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Hardened v4 commit endpoint validating spoken phrase + one-time token or token-gated UI approval."""
    try:
        commit_result = commit_work_order_and_reserve(
            draft_wo_id=work_order_id,
            auth_mode=payload.auth_mode,
            token=payload.token,
            spoken_phrase=payload.spoken_phrase,
            approved_by=payload.approved_by,
            session_id=payload.session_id,
            require_token_for_ui=True,
            require_loto_ack=payload.require_loto_ack,
            idempotent=True,
            session=db,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    wo = db.get(WorkOrder, commit_result["wo_id"])
    assert wo is not None
    return {
        **commit_result,
        "work_order": _serialize_work_order(db, wo),
    }


@router.post("/{work_order_id}/request-changes")
def request_changes_endpoint(
    work_order_id: str,
    payload: RequestChangesPayload,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Request revisions on a DRAFT work order without approving or reserving parts."""
    wo = db.get(WorkOrder, work_order_id.strip().upper())
    if wo is None:
        raise HTTPException(status_code=404, detail=f"Work order '{work_order_id}' not found.")
    if wo.status != "DRAFT":
        raise HTTPException(
            status_code=409,
            detail=f"Cannot request changes on work order with status '{wo.status}'.",
        )
    wo.status = "CHANGES_REQUESTED"
    wo.review_notes = payload.comment.strip()
    if payload.session_id:
        linked = db.get(IncidentSession, payload.session_id)
        if linked is not None and linked.state in (
            WorkflowState.DRAFT_STAGED.value,
            WorkflowState.CONFIRMATION_GATE.value,
        ):
            transition_session_state(
                db,
                linked,
                WorkflowState.PLAN_SYNTHESIS,
                actor=payload.requested_by,
                details={"reason": "changes_requested", "work_order_id": wo.id},
            )
    record_audit_event(
        db,
        "CHANGES_REQUESTED",
        session_id=payload.session_id,
        work_order_id=wo.id,
        actor=payload.requested_by,
        auth_mode="UI_APPROVAL",
        outcome="SUCCESS",
        details={"comment": payload.comment},
    )
    db.commit()
    db.refresh(wo)
    return {
        "work_order_id": wo.id,
        "status": wo.status,
        "requested_by": payload.requested_by,
        "comment": payload.comment,
        "parts_reserved": False,
        "work_order": _serialize_work_order(db, wo),
    }


@router.post("/{work_order_id}/steps/{step_number}")
def update_work_order_step(
    work_order_id: str,
    step_number: int,
    payload: ToggleWorkOrderStepRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Persist execution step completion directly on the WorkOrder with LOTO order enforcement."""
    wo = db.get(WorkOrder, work_order_id.strip().upper())
    if wo is None:
        raise HTTPException(status_code=404, detail=f"Work order '{work_order_id}' not found.")
    if wo.status != "APPROVED":
        raise HTTPException(
            status_code=409,
            detail=(
                f"Execution steps are read-only until work order '{wo.id}' is APPROVED "
                f"(current status: '{wo.status}')."
            ),
        )

    steps = [dict(s) for s in (wo.execution_steps or [])]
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
    if not payload.completed:
        for step in steps:
            if int(step.get("step", -1)) > step_number:
                step["completed"] = False

    # Assign a fresh list copy so SQLAlchemy always marks the JSON column dirty
    wo.execution_steps = [*steps]
    db.commit()
    db.refresh(wo)
    return {
        "work_order_id": wo.id,
        "step": target_step,
        "execution_steps": wo.execution_steps,
        "work_order": _serialize_work_order(db, wo),
        "safety_note": "Dashboard checklist tick is a workflow aid and not proof of physical zero-energy verification.",
    }
