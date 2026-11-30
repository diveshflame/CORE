"""Human-in-the-loop work order approval service.

CRITICAL SAFETY BOUNDARY:
This function is exposed ONLY through the FastAPI UI approval endpoint
(`POST /api/work-orders/{id}/approve`) and MUST NEVER be registered as an agent tool.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend.db.models import InventoryPart, PartReservation, WorkOrder
from backend.db.session import SessionLocal


def approve_work_order(
    work_order_id: str,
    approved_by: str,
    session: Session | None = None,
) -> dict[str, Any]:
    """Approve a DRAFT work order and atomically reserve all requested parts.

    Args:
        work_order_id: ID of the DRAFT work order (e.g. "WO-9042").
        approved_by: Identifier of the authorized human approver.
        session: Optional existing SQLAlchemy session.

    Returns:
        Dictionary with updated work order state and created part reservations.
    """
    approver = approved_by.strip()
    if not approver:
        raise ValueError("approved_by must be a non-empty human approver name.")

    owns_session = session is None
    db = SessionLocal() if owns_session else session
    assert db is not None

    try:
        wo = db.get(WorkOrder, work_order_id.strip().upper())
        if wo is None:
            raise LookupError(f"Work order '{work_order_id}' not found.")
        if wo.status != "DRAFT":
            raise ValueError(
                f"Work order '{wo.id}' has status '{wo.status}' and cannot be approved (must be DRAFT)."
            )

        now = datetime.now(timezone.utc)
        created_reservations: list[dict[str, Any]] = []

        for item in wo.parts_requested:
            part_num = str(item["part_number"]).strip().upper()
            qty = int(item.get("quantity", 1))
            if qty <= 0:
                raise ValueError(f"Invalid requested quantity {qty} for part {part_num}.")

            part = db.get(InventoryPart, part_num)
            if part is None:
                raise LookupError(f"Requested part '{part_num}' not found in inventory.")

            available = part.quantity_in_stock - part.quantity_reserved
            if available < qty:
                raise ValueError(
                    f"Insufficient available stock for {part_num}: requested {qty}, available {available}."
                )

            part.quantity_reserved += qty
            reservation = PartReservation(
                work_order_id=wo.id,
                part_number=part.part_number,
                quantity=qty,
                status="RESERVED",
                reserved_at=now,
                reserved_by=approver,
            )
            db.add(reservation)
            db.flush()
            created_reservations.append(
                {
                    "reservation_id": reservation.id,
                    "work_order_id": wo.id,
                    "part_number": part.part_number,
                    "quantity": qty,
                    "status": reservation.status,
                    "warehouse_location": part.warehouse_location,
                    "remaining_available": part.quantity_in_stock - part.quantity_reserved,
                }
            )

        wo.status = "APPROVED"
        wo.approved_at = now
        wo.approved_by = approver
        db.commit()
        db.refresh(wo)

        return {
            "work_order_id": wo.id,
            "status": wo.status,
            "approved_by": wo.approved_by,
            "approved_at": wo.approved_at.isoformat() if wo.approved_at else None,
            "reservations": created_reservations,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        if owns_session:
            db.close()
