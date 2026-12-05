"""Phase 2 defect regression tests: D8/D10 (work-order step & non-DRAFT persistence) and D12 (in-place CHANGES_REQUESTED revision)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.app.main import app
from backend.db.models import (
    AuditEvent,
    ConfirmationToken,
    InventoryPart,
    PartReservation,
    WorkOrder,
)
from backend.db.session import SessionLocal, init_db
from backend.tools.draft_work_order import draft_work_order

init_db()


def _cleanup(work_order_ids: list[str], restore_reserved: dict[str, int] | None = None) -> None:
    with SessionLocal() as db:
        for wo_id in work_order_ids:
            db.execute(delete(PartReservation).where(PartReservation.work_order_id == wo_id))
            db.execute(delete(ConfirmationToken).where(ConfirmationToken.draft_wo_id == wo_id))
            db.execute(delete(AuditEvent).where(AuditEvent.work_order_id == wo_id))
            db.execute(delete(WorkOrder).where(WorkOrder.id == wo_id))
        if restore_reserved:
            for part_num, qty in restore_reserved.items():
                part = db.get(InventoryPart, part_num)
                if part is not None:
                    part.quantity_reserved = qty
        db.commit()


def test_d8_d10_work_order_step_ticks_persist_with_loto_order() -> None:
    wo_id = "WO-P2-STEPS"
    with SessionLocal() as db:
        skf_before = db.get(InventoryPart, "SKF-7014").quantity_reserved
    _cleanup([wo_id], {"SKF-7014": skf_before})
    client = TestClient(app)
    try:
        draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="Step persistence test",
            recommended_option="Option A",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
            execution_steps=[
                {"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False},
                {"step": 2, "instruction": "Extract cartridge (72 Nm, Tool #PUL-402)", "completed": False},
                {"step": 3, "instruction": "Seat ceramic bearing pack (SKF-7014)", "completed": False},
            ],
            sources=["INC-8821", "LOTO-E-12"],
            work_order_id=wo_id,
        )

        # D21: Steps are read-only until work order is APPROVED
        assert client.post(f"/api/work-orders/{wo_id}/steps/1", json={"completed": True}).status_code == 409

        # Approve work order first
        assert (
            client.post(
                f"/api/work-orders/{wo_id}/approve",
                json={"approved_by": "K. Nakamura (Shift Supervisor)"},
            ).status_code
            == 200
        )

        # LOTO lock enforced on work-order step endpoint
        assert client.post(f"/api/work-orders/{wo_id}/steps/3", json={"completed": True}).status_code == 409

        # Tick Step 1 and Step 2 -> persisted on WorkOrder
        assert client.post(f"/api/work-orders/{wo_id}/steps/1", json={"completed": True}).status_code == 200
        assert client.post(f"/api/work-orders/{wo_id}/steps/2", json={"completed": True}).status_code == 200

        # Simulate page refresh: GET /api/work-orders?machine_id=K-402 returns persisted step ticks
        listed = client.get("/api/work-orders", params={"machine_id": "K-402"}).json()["work_orders"]
        found = next(w for w in listed if w["id"] == wo_id)
        assert [s["completed"] for s in found["execution_steps"]] == [True, True, False]

        # Unticking Step 1 clears Step 2
        r_untick = client.post(f"/api/work-orders/{wo_id}/steps/1", json={"completed": False})
        assert r_untick.status_code == 200
        assert [s["completed"] for s in r_untick.json()["execution_steps"]] == [False, False, False]
    finally:
        _cleanup([wo_id], {"SKF-7014": skf_before})


def test_d12_changes_requested_revision_preserves_id_and_allows_approval() -> None:
    wo_id = "WO-P2-REV"
    with SessionLocal() as db:
        skf_before = db.get(InventoryPart, "SKF-7014").quantity_reserved
        fag_before = db.get(InventoryPart, "FAG-B7014-C").quantity_reserved

    _cleanup([wo_id], {"SKF-7014": skf_before, "FAG-B7014-C": fag_before})
    client = TestClient(app)
    try:
        # 1. Create initial DRAFT
        d1 = draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="Initial K-402 bearing swap",
            recommended_option="Option A: SKF-7014",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
            execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)"}],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            work_order_id=wo_id,
        )
        assert d1["status"] == "DRAFT"
        assert d1["revised"] is False

        # 2. Request changes -> stores review_notes, zero reservations
        rc = client.post(
            f"/api/work-orders/{wo_id}/request-changes",
            json={"requested_by": "K. Nakamura", "comment": "Use approved alternate FAG-B7014-C"},
        )
        assert rc.status_code == 200
        assert rc.json()["status"] == "CHANGES_REQUESTED"
        assert rc.json()["work_order"]["review_notes"] == "Use approved alternate FAG-B7014-C"

        # 3. Revise in-place via draft_work_order -> same ID returns to DRAFT, zero reservations
        d2 = draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="Revised K-402 bearing swap (FAG-B7014-C)",
            recommended_option="Option B: Approved alternate FAG-B7014-C",
            estimated_recovery_min=40,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "FAG-B7014-C", "quantity": 1}],
            execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)"}],
            sources=["INC-8821", "LOTO-E-12", "ENG-ALT-2025-11"],
            work_order_id=wo_id,
        )
        assert d2["work_order_id"] == wo_id
        assert d2["status"] == "DRAFT"
        assert d2["revised"] is True
        assert d2["parts_reserved"] is False
        assert d2["confirmation_token"] != d1["confirmation_token"]

        with SessionLocal() as db:
            revised_audits = db.scalars(
                select(AuditEvent).where(
                    AuditEvent.work_order_id == wo_id,
                    AuditEvent.event_type == "DRAFT_REVISED",
                )
            ).all()
            assert len(revised_audits) == 1
            assert revised_audits[0].details.get("review_notes") == "Use approved alternate FAG-B7014-C"

        # 4. Now human approval succeeds on the same WO ID
        ap = client.post(
            f"/api/work-orders/{wo_id}/approve",
            json={"approved_by": "K. Nakamura (Shift Supervisor)"},
        )
        assert ap.status_code == 200
        assert ap.json()["status"] == "APPROVED"

        # 5. Once APPROVED, draft_work_order must NOT overwrite it
        with pytest.raises(ValueError, match="already exists"):
            draft_work_order(
                machine_id="K-402",
                alarm_code="E-914",
                title="Illegal overwrite",
                recommended_option="Option X",
                estimated_recovery_min=35,
                loto_procedure_id="E-12",
                parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
                execution_steps=[{"step": 1, "instruction": "LOTO E-12"}],
                sources=["INC-8821"],
                work_order_id=wo_id,
            )
    finally:
        _cleanup([wo_id], {"SKF-7014": skf_before, "FAG-B7014-C": fag_before})
