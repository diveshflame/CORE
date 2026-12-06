"""Phase 1 defect regression tests: D7 (LOTO step lock), D1 (source separation), D2 (strict draft schema), D14 (duplicate approval audit)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import delete, select

from backend.agents.runner import _partition_sources
from backend.agents.schemas import ExecutionStep, RecoveryPlan, ToolCallRecord
from backend.app.main import app
from backend.db.models import (
    AuditEvent,
    ConfirmationToken,
    IncidentSession,
    InventoryPart,
    PartReservation,
    WorkOrder,
)
from backend.db.session import SessionLocal
from backend.tools.draft_work_order import draft_work_order


def _cleanup(
    work_order_ids: list[str] | None = None,
    session_ids: list[str] | None = None,
    restore_reserved: dict[str, int] | None = None,
) -> None:
    with SessionLocal() as db:
        for wo_id in work_order_ids or []:
            db.execute(delete(PartReservation).where(PartReservation.work_order_id == wo_id))
            db.execute(delete(ConfirmationToken).where(ConfirmationToken.draft_wo_id == wo_id))
            db.execute(delete(AuditEvent).where(AuditEvent.work_order_id == wo_id))
            db.execute(delete(WorkOrder).where(WorkOrder.id == wo_id))
        for sid in session_ids or []:
            db.execute(delete(AuditEvent).where(AuditEvent.session_id == sid))
            db.execute(delete(IncidentSession).where(IncidentSession.session_id == sid))
        if restore_reserved:
            for part_num, qty in restore_reserved.items():
                part = db.get(InventoryPart, part_num)
                if part is not None:
                    part.quantity_reserved = qty
        db.commit()


def test_d7_loto_step_order_enforced_and_untick_relocks() -> None:
    sid = "sess-phase1-d7"
    _cleanup(session_ids=[sid])
    with SessionLocal() as db:
        db.add(
            IncidentSession(
                session_id=sid,
                asset_id="K-402",
                alarm_code="E-914",
                state="CONFIRMATION_GATE",
                plan={
                    "machine_id": "K-402",
                    "alarm_code": "E-914",
                    "finding": "Matches #8821",
                    "recommended_option": "Option A",
                    "estimated_recovery_min": 35,
                    "loto_procedure_id": "E-12",
                    "steps": [
                        {"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False},
                        {"step": 2, "instruction": "Extract cartridge (72 Nm, Tool #PUL-402)", "completed": False},
                        {"step": 3, "instruction": "Seat ceramic bearing pack (SKF-7014)", "completed": False},
                    ],
                    "sources": ["INC-8821", "LOTO-E-12"],
                },
            )
        )
        db.commit()

    client = TestClient(app)
    try:
        # Step 3 cannot be ticked before Step 1 (LOTO) is completed
        r_locked = client.post(f"/api/incidents/{sid}/steps/3", json={"completed": True})
        assert r_locked.status_code == 409
        assert "LOTO" in r_locked.json()["detail"]

        # Tick Step 1 -> unlocks Steps 2 and 3
        assert client.post(f"/api/incidents/{sid}/steps/1", json={"completed": True}).status_code == 200
        assert client.post(f"/api/incidents/{sid}/steps/2", json={"completed": True}).status_code == 200
        assert client.post(f"/api/incidents/{sid}/steps/3", json={"completed": True}).status_code == 200

        # Unticking Step 1 must clear and re-lock Steps 2 and 3
        r_untick = client.post(f"/api/incidents/{sid}/steps/1", json={"completed": False})
        assert r_untick.status_code == 200
        steps_after = r_untick.json()["plan"]["steps"]
        assert [s["completed"] for s in steps_after] == [False, False, False]

        # Step 3 is locked again
        r_relocked = client.post(f"/api/incidents/{sid}/steps/3", json={"completed": True})
        assert r_relocked.status_code == 409
    finally:
        _cleanup(session_ids=[sid])


def test_d1_ruled_out_incidents_excluded_from_supporting_sources() -> None:
    plan = RecoveryPlan(
        machine_id="K-402",
        alarm_code="E-914",
        finding="Matches incident #8821; #8765 ruled out.",
        matched_incident_number=8821,
        recommended_option="Option A",
        estimated_recovery_min=35,
        loto_procedure_id="E-12",
        steps=[ExecutionStep(step=1, instruction="Zero-energy verification (LOTO #E-12)")],
        sources=["INC-8821", "MAN-K402-E914", "LOTO-E-12"],
    )
    tool_calls = [
        ToolCallRecord(
            name="get_maintenance_history",
            response={"sources": ["INC-8821", "INC-8765", "INC-8712"]},
        ),
        ToolCallRecord(
            name="check_inventory",
            response={"sources": ["INV-SKF-7014"]},
        ),
    ]

    supporting, ruled_out = _partition_sources(plan, tool_calls)
    assert "INC-8821" in supporting
    assert "MAN-K402-E914" in supporting
    assert "LOTO-E-12" in supporting
    assert "INV-SKF-7014" in supporting
    assert "INC-8765" not in supporting
    assert "INC-8712" not in supporting
    assert ruled_out == ["INC-8765", "INC-8712"]


def test_d2_draft_work_order_rejects_stray_keys() -> None:
    wo_id = "WO-P1-STRAY"
    _cleanup(work_order_ids=[wo_id])
    try:
        with pytest.raises(ValidationError):
            draft_work_order(
                machine_id="K-402",
                alarm_code="E-914",
                title="Stray step key test",
                recommended_option="Option A",
                estimated_recovery_min=35,
                loto_procedure_id="E-12",
                parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
                execution_steps=[
                    {"step": 1, "instruction": "LOTO E-12"},
                    {"step": 2, "instruction": "Extract cartridge", "torque_npm": 72},
                ],
                sources=["INC-8821", "LOTO-E-12"],
                work_order_id=wo_id,
            )

        with pytest.raises(ValidationError):
            draft_work_order(
                machine_id="K-402",
                alarm_code="E-914",
                title="Stray part key test",
                recommended_option="Option A",
                estimated_recovery_min=35,
                loto_procedure_id="E-12",
                parts_requested=[{"part_number": "SKF-7014", "quantity": 1, "unexpected": "bad"}],
                execution_steps=[{"step": 1, "instruction": "LOTO E-12"}],
                sources=["INC-8821", "LOTO-E-12"],
                work_order_id=wo_id,
            )

        with SessionLocal() as db:
            assert db.get(WorkOrder, wo_id) is None
    finally:
        _cleanup(work_order_ids=[wo_id])


def test_d14_duplicate_approval_writes_rejection_audit_row() -> None:
    wo_id = "WO-P1-DUPAUD"
    with SessionLocal() as db:
        skf_before = db.get(InventoryPart, "SKF-7014").quantity_reserved

    _cleanup(work_order_ids=[wo_id], restore_reserved={"SKF-7014": skf_before})
    client = TestClient(app)
    try:
        draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="Duplicate approval audit test",
            recommended_option="Option A",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
            execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)"}],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            work_order_id=wo_id,
        )

        r1 = client.post(
            f"/api/work-orders/{wo_id}/approve",
            json={"approved_by": "K. Nakamura (Shift Supervisor)"},
        )
        assert r1.status_code == 200

        r2 = client.post(
            f"/api/work-orders/{wo_id}/approve",
            json={"approved_by": "K. Nakamura (Shift Supervisor)"},
        )
        assert r2.status_code == 409

        with SessionLocal() as db:
            rejected = db.scalars(
                select(AuditEvent).where(
                    AuditEvent.work_order_id == wo_id,
                    AuditEvent.outcome == "REJECTED",
                    AuditEvent.event_type == "DUPLICATE_APPROVAL_REJECTED",
                )
            ).all()
            assert len(rejected) == 1
            assert rejected[0].actor == "K. Nakamura (Shift Supervisor)"
            assert rejected[0].auth_mode == "UI_APPROVAL"
            reservations = db.scalars(
                select(PartReservation).where(PartReservation.work_order_id == wo_id)
            ).all()
            assert len(reservations) == 1
    finally:
        _cleanup(work_order_ids=[wo_id], restore_reserved={"SKF-7014": skf_before})
