"""Safety tests enforcing C.O.R.E. human-in-the-loop approval and sourcing boundaries."""

from __future__ import annotations

import inspect

import pytest
from sqlalchemy import delete, select

from backend.app.services.work_order_approval import approve_work_order
from backend.db.models import InventoryPart, PartReservation, WorkOrder
from backend.db.session import SessionLocal
from backend.tools import AGENT_TOOLS, draft_work_order


def _cleanup_work_order_and_restore_stock(work_order_id: str, restore_parts: dict[str, int]) -> None:
    with SessionLocal() as session:
        session.execute(delete(PartReservation).where(PartReservation.work_order_id == work_order_id))
        session.execute(delete(WorkOrder).where(WorkOrder.id == work_order_id))
        for part_num, original_reserved in restore_parts.items():
            part = session.get(InventoryPart, part_num)
            if part is not None:
                part.quantity_reserved = original_reserved
        session.commit()


def test_approve_work_order_is_absent_from_agent_tools() -> None:
    tool_names = [fn.__name__ for fn in AGENT_TOOLS]
    assert approve_work_order not in AGENT_TOOLS
    assert "approve_work_order" not in tool_names
    assert not any(name.lower().startswith("approve") for name in tool_names)


def test_draft_work_order_cannot_accept_status_or_skip_sources() -> None:
    sig = inspect.signature(draft_work_order)
    assert "status" not in sig.parameters
    assert "approved_by" not in sig.parameters

    with pytest.raises(ValueError, match="source reference"):
        draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="Unsourced plan",
            recommended_option="Option X",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
            execution_steps=[{"step": 1, "instruction": "LOTO E-12"}],
            sources=[],
            work_order_id="WO-TEST-UNSC",
        )


def test_draft_creates_no_reservations_until_human_approval() -> None:
    wo_id = "WO-TEST-M2-SAFE"
    with SessionLocal() as session:
        skf_before = session.get(InventoryPart, "SKF-7014").quantity_reserved
        sr_before = session.get(InventoryPart, "SR-402").quantity_reserved

    _cleanup_work_order_and_restore_stock(wo_id, {"SKF-7014": skf_before, "SR-402": sr_before})

    try:
        draft = draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="K-402 bearing swap safety check",
            recommended_option="Option A: Express bearing replacement",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[
                {"part_number": "SKF-7014", "quantity": 1},
                {"part_number": "SR-402", "quantity": 1},
            ],
            execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)"}],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            work_order_id=wo_id,
        )
        assert draft["status"] == "DRAFT"

        with SessionLocal() as session:
            wo_db = session.get(WorkOrder, wo_id)
            assert wo_db is not None
            assert wo_db.status == "DRAFT"
            assert wo_db.approved_at is None
            assert wo_db.approved_by is None

            reservations_before = session.scalars(
                select(PartReservation).where(PartReservation.work_order_id == wo_id)
            ).all()
            assert reservations_before == []
            assert session.get(InventoryPart, "SKF-7014").quantity_reserved == skf_before
            assert session.get(InventoryPart, "SR-402").quantity_reserved == sr_before

        approved = approve_work_order(wo_id, approved_by="K. Nakamura (Shift Supervisor)")
        assert approved["status"] == "APPROVED"
        assert len(approved["reservations"]) == 2

        with SessionLocal() as session:
            wo_after = session.get(WorkOrder, wo_id)
            assert wo_after is not None
            assert wo_after.status == "APPROVED"
            assert wo_after.approved_by == "K. Nakamura (Shift Supervisor)"
            assert wo_after.approved_at is not None

            reservations_after = session.scalars(
                select(PartReservation).where(PartReservation.work_order_id == wo_id)
            ).all()
            assert len(reservations_after) == 2
            assert session.get(InventoryPart, "SKF-7014").quantity_reserved == skf_before + 1
            assert session.get(InventoryPart, "SR-402").quantity_reserved == sr_before + 1
    finally:
        _cleanup_work_order_and_restore_stock(wo_id, {"SKF-7014": skf_before, "SR-402": sr_before})
