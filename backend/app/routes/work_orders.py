"""Work order listing, inspection, change request, and human approval endpoints.

CRITICAL SAFETY BOUNDARY:
`POST /api/work-orders/{work_order_id}/approve` is the ONLY endpoint that approves
a DRAFT work order and reserves parts in inventory.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.services.work_order_approval import approve_work_order
from backend.db.models import InventoryPart, PartReservation, WorkOrder
from backend.db.session import get_db

router = APIRouter(prefix="/api/work-orders", tags=["work-orders"])


class ApproveWorkOrderRequest(BaseModel):
    approved_by: str = Field(min_length=1, description="Authorized human approver name and ID.")


class RequestChangesPayload(BaseModel):
    requested_by: str = Field(default="M. Vasquez (#4091)")
    comment: str = Field(default="Requested plan revision before approval.")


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


@router.post("/{work_order_id}/approve")
def approve_work_order_endpoint(
    work_order_id: str,
    payload: ApproveWorkOrderRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Human approval gate: approves a DRAFT work order and reserves parts atomically."""
    try:
        approval_result = approve_work_order(
            work_order_id=work_order_id,
            approved_by=payload.approved_by,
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
