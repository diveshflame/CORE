"""Tests for D21 (steps read-only until APPROVED) and D22 (Request changes notes -> automatic DRAFT revision)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.agents.schemas import AgentTurnResult, ExecutionStep, RecoveryOption, RecoveryPart, RecoveryPlan, ToolCallRecord
from backend.app.main import app
from backend.app.routes.incidents import get_agent_runner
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


def test_d21_steps_readonly_until_approved_then_loto_order_enforced() -> None:
    wo_id = "WO-D21-TEST"
    with SessionLocal() as db:
        skf_before = db.get(InventoryPart, "SKF-7014").quantity_reserved
    _cleanup(work_order_ids=[wo_id], restore_reserved={"SKF-7014": skf_before})

    client = TestClient(app)
    try:
        draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="D21 read-only step test",
            recommended_option="Option A",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
            execution_steps=[
                {"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False},
                {"step": 2, "instruction": "Extract cartridge (72 Nm, Tool #PUL-402)", "completed": False},
                {"step": 3, "instruction": "Seat bearing pack (SKF-7014)", "completed": False},
            ],
            sources=["INC-8821", "LOTO-E-12"],
            work_order_id=wo_id,
        )

        # Blocked in DRAFT
        r_draft = client.post(f"/api/work-orders/{wo_id}/steps/1", json={"completed": True})
        assert r_draft.status_code == 409
        assert "APPROVED" in r_draft.json()["detail"]

        # Blocked in CHANGES_REQUESTED
        r_rc = client.post(
            f"/api/work-orders/{wo_id}/request-changes",
            json={"requested_by": "K. Nakamura", "comment": "Check seal"},
        )
        assert r_rc.status_code == 200
        r_chg = client.post(f"/api/work-orders/{wo_id}/steps/1", json={"completed": True})
        assert r_chg.status_code == 409
        assert "APPROVED" in r_chg.json()["detail"]

        # Revise back to DRAFT and approve
        draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="D21 revised draft",
            recommended_option="Option A",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
            execution_steps=[
                {"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False},
                {"step": 2, "instruction": "Extract cartridge (72 Nm, Tool #PUL-402)", "completed": False},
                {"step": 3, "instruction": "Seat bearing pack (SKF-7014)", "completed": False},
            ],
            sources=["INC-8821", "LOTO-E-12"],
            work_order_id=wo_id,
        )
        assert (
            client.post(
                f"/api/work-orders/{wo_id}/approve",
                json={"approved_by": "K. Nakamura (Shift Supervisor)"},
            ).status_code
            == 200
        )

        # Once APPROVED, LOTO ordering is still enforced
        assert client.post(f"/api/work-orders/{wo_id}/steps/3", json={"completed": True}).status_code == 409
        assert client.post(f"/api/work-orders/{wo_id}/steps/1", json={"completed": True}).status_code == 200
        assert client.post(f"/api/work-orders/{wo_id}/steps/2", json={"completed": True}).status_code == 200
    finally:
        _cleanup(work_order_ids=[wo_id], restore_reserved={"SKF-7014": skf_before})


def test_d22_request_changes_notes_trigger_in_place_draft_revision() -> None:
    wo_id = "WO-D22-REV"
    sid = "sess-d22-rev"
    _cleanup(work_order_ids=[wo_id], session_ids=[sid])

    # Create initial DRAFT work order
    draft_work_order(
        machine_id="K-402",
        alarm_code="E-914",
        title="Initial K-402 draft",
        recommended_option="Option A: SKF-7014",
        estimated_recovery_min=35,
        loto_procedure_id="E-12",
        parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
        execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False}],
        sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
        work_order_id=wo_id,
        session_id=sid,
    )

    async def fake_revision_runner(message: str, session_id: str | None, user_id: str) -> AgentTurnResult:
        assert "Use approved alternate FAG-B7014-C" in message
        revised = draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="Revised K-402 bearing swap (FAG-B7014-C)",
            recommended_option="Option B: Approved alternate FAG-B7014-C",
            estimated_recovery_min=40,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "FAG-B7014-C", "quantity": 1}],
            execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False}],
            sources=["INC-8821", "LOTO-E-12", "ENG-ALT-2025-11"],
            work_order_id=wo_id,
            session_id=session_id,
        )
        plan = RecoveryPlan(
            machine_id="K-402",
            alarm_code="E-914",
            finding="Revised plan per supervisor notes to use approved alternate FAG-B7014-C.",
            matched_incident_number=8821,
            recommended_option="Option B: Approved alternate FAG-B7014-C",
            estimated_recovery_min=40,
            loto_procedure_id="E-12",
            parts=[
                RecoveryPart(
                    part_number="FAG-B7014-C",
                    name="FAG Ceramic Bearing Alternate",
                    quantity=1,
                    in_stock=True,
                    available_quantity=2,
                    is_alternate=True,
                    approval_ref="ENG-ALT-2025-11",
                )
            ],
            options_compared=[
                RecoveryOption(
                    name="Option B: Approved alternate FAG-B7014-C",
                    summary="Swapped to engineering-approved alternate.",
                    estimated_recovery_min=40,
                    recommended=True,
                )
            ],
            steps=[ExecutionStep(step=1, instruction="Zero-energy verification (LOTO #E-12)", completed=False)],
            sources=["INC-8821", "LOTO-E-12", "ENG-ALT-2025-11"],
            draft_work_order_id=revised["work_order_id"],
            requires_human_approval=True,
        )
        return AgentTurnResult(
            session_id=session_id or sid,
            reply=f"Revised {wo_id} back to DRAFT using approved alternate FAG-B7014-C per your notes.",
            plan=plan,
            tool_calls=[ToolCallRecord(name="draft_work_order", response=revised)],
            sources=["INC-8821", "LOTO-E-12", "ENG-ALT-2025-11"],
            elapsed_ms=250,
        )

    app.dependency_overrides[get_agent_runner] = lambda: fake_revision_runner
    client = TestClient(app)
    try:
        # 1. Submit request-changes with required notes
        rc = client.post(
            f"/api/work-orders/{wo_id}/request-changes",
            json={
                "requested_by": "K. Nakamura (Shift Supervisor)",
                "comment": "Use approved alternate FAG-B7014-C",
                "session_id": sid,
            },
        )
        assert rc.status_code == 200
        assert rc.json()["status"] == "CHANGES_REQUESTED"
        assert rc.json()["work_order"]["review_notes"] == "Use approved alternate FAG-B7014-C"

        # 2. Automatic chat send triggers in-place revision (CHANGES_REQUESTED -> DRAFT)
        chat_res = client.post(
            "/api/incidents/chat",
            json={
                "session_id": sid,
                "machine_id": "K-402",
                "message": (
                    f"Revision requested on {wo_id} by K. Nakamura (Shift Supervisor): "
                    "Use approved alternate FAG-B7014-C"
                ),
            },
        )
        assert chat_res.status_code == 200
        body = chat_res.json()
        assert body["draft_work_order"]["id"] == wo_id
        assert body["draft_work_order"]["status"] == "DRAFT"
        assert body["draft_work_order"]["approved_at"] is None
        assert body["draft_work_order"]["approved_by"] is None
        assert any("Use approved alternate FAG-B7014-C" in m["text"] for m in body["messages"] if m["role"] == "user")
        assert any("Revised" in m["text"] for m in body["messages"] if m["role"] == "agent")

        # 3. Verify DRAFT_REVISED audit event & zero part reservations
        with SessionLocal() as db:
            audits = db.scalars(
                select(AuditEvent).where(
                    AuditEvent.work_order_id == wo_id,
                    AuditEvent.event_type == "DRAFT_REVISED",
                )
            ).all()
            assert len(audits) == 1
            assert audits[0].details.get("review_notes") == "Use approved alternate FAG-B7014-C"
            reservations = db.scalars(
                select(PartReservation).where(PartReservation.work_order_id == wo_id)
            ).all()
            assert reservations == []
    finally:
        app.dependency_overrides.pop(get_agent_runner, None)
        _cleanup(work_order_ids=[wo_id], session_ids=[sid])
