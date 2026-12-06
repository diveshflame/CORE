"""API tests for M6 Dashboard endpoints (incidents chat, plans, sources, work orders, approval)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import delete

from backend.agents.schemas import (
    AgentTurnResult,
    ExecutionStep,
    RecoveryOption,
    RecoveryPart,
    RecoveryPlan,
    ToolCallRecord,
)
from backend.app.main import app
from backend.app.routes.incidents import _SESSIONS, get_agent_runner
from backend.db.models import InventoryPart, PartReservation, WorkOrder
from backend.db.session import SessionLocal
from backend.tools import draft_work_order


def _cleanup_wo(work_order_id: str, restore_reserved: dict[str, int] | None = None) -> None:
    with SessionLocal() as session:
        session.execute(delete(PartReservation).where(PartReservation.work_order_id == work_order_id))
        session.execute(delete(WorkOrder).where(WorkOrder.id == work_order_id))
        if restore_reserved:
            for part_num, qty in restore_reserved.items():
                part = session.get(InventoryPart, part_num)
                if part is not None:
                    part.quantity_reserved = qty
        session.commit()


def test_health_and_machine_telemetry_endpoints() -> None:
    client = TestClient(app)
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    m_res = client.get("/api/machines/K-402")
    assert m_res.status_code == 200
    body = m_res.json()
    assert body["machine"]["id"] == "K-402"
    assert body["machine"]["location"] == "Bay 08-B"
    assert body["alarm"]["alarm_code"] == "E-914"
    assert body["alarm"]["sensor_readings"]["current_a"]["value"] == 84.2

    missing = client.get("/api/machines/Z-999")
    assert missing.status_code == 404


def test_incident_chat_plan_sources_and_human_approval_flow() -> None:
    wo_id = "WO-TEST-M6-API"
    with SessionLocal() as session:
        skf_before = session.get(InventoryPart, "SKF-7014").quantity_reserved
        sr_before = session.get(InventoryPart, "SR-402").quantity_reserved

    _cleanup_wo(wo_id, {"SKF-7014": skf_before, "SR-402": sr_before})
    _SESSIONS.clear()

    async def fake_agent_runner(message: str, session_id: str | None = None, user_id: str = "technician") -> AgentTurnResult:
        draft = draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="Express bearing assembly replacement",
            recommended_option="Option A: Express bearing assembly replacement & inverter gate reset",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[
                {"part_number": "SKF-7014", "quantity": 1},
                {"part_number": "SR-402", "quantity": 1},
            ],
            execution_steps=[
                {"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False},
                {"step": 2, "instruction": "Extract quick-release cartridge. Torque 72 Nm, Tool #PUL-402", "completed": False},
            ],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            work_order_id=wo_id,
        )
        plan = RecoveryPlan(
            machine_id="K-402",
            alarm_code="E-914",
            finding="Matches past incident #8821. Fast-path bearing kit SKF-7014 in stock at Warehouse Bay 14-B.",
            matched_incident_number=8821,
            recommended_option="Option A: Express bearing assembly replacement & inverter gate reset",
            estimated_recovery_min=35,
            confidence_pct=94,
            loto_procedure_id="E-12",
            parts=[
                RecoveryPart(
                    part_number="SKF-7014",
                    name="Pre-Calibrated Ceramic Spindle Bearing Pack",
                    quantity=1,
                    in_stock=True,
                    available_quantity=3,
                    warehouse_location="Warehouse Bay 14-B",
                ),
                RecoveryPart(
                    part_number="SR-402",
                    name="Viton Spindle Shaft Seal",
                    quantity=1,
                    in_stock=True,
                    available_quantity=12,
                    warehouse_location="Warehouse Bay 14-B",
                ),
            ],
            options_compared=[
                RecoveryOption(
                    name="Option A: Express bearing assembly replacement & inverter gate reset",
                    summary="Modular front bearing swap without dismounting spindle frame.",
                    estimated_recovery_min=35,
                    recommended=True,
                )
            ],
            steps=[
                ExecutionStep(step=1, instruction="Zero-energy verification (LOTO #E-12)", completed=False),
                ExecutionStep(step=2, instruction="Extract quick-release cartridge. Torque 72 Nm, Tool #PUL-402", tool="PUL-402", torque_nm=72, completed=False),
            ],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            draft_work_order_id=draft["work_order_id"],
            requires_human_approval=True,
        )
        return AgentTurnResult(
            session_id=session_id or "test-sess",
            reply="Matched incident #8821. Drafted work order for human approval.",
            plan=plan,
            tool_calls=[ToolCallRecord(name="get_maintenance_history"), ToolCallRecord(name="draft_work_order")],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            elapsed_ms=420,
        )

    app.dependency_overrides[get_agent_runner] = lambda: fake_agent_runner
    client = TestClient(app)
    try:
        # 1. Start incident chat
        chat_res = client.post(
            "/api/incidents/chat",
            json={"message": "Spindle drive on CNC K-402 tripped with Alarm E-914. Bearings locked."},
        )
        assert chat_res.status_code == 200
        chat_data = chat_res.json()
        sid = chat_data["session_id"]
        assert chat_data["plan"]["matched_incident_number"] == 8821
        assert "INC-8821" in chat_data["sources"]
        assert chat_data["draft_work_order"]["id"] == wo_id
        assert chat_data["draft_work_order"]["status"] == "DRAFT"

        # 2. Fetch plan & sources endpoint
        plan_res = client.get(f"/api/incidents/{sid}/plan")
        assert plan_res.status_code == 200
        assert plan_res.json()["plan"]["estimated_recovery_min"] == 35
        assert "LOTO-E-12" in plan_res.json()["sources"]

        # 3. Toggle execution step
        step_res = client.post(f"/api/incidents/{sid}/steps/1", json={"completed": True})
        assert step_res.status_code == 200
        assert step_res.json()["step"]["completed"] is True

        # 4. List DRAFT work orders & verify zero reservations before approval
        list_res = client.get("/api/work-orders", params={"status": "DRAFT"})
        assert list_res.status_code == 200
        draft_ids = [w["id"] for w in list_res.json()["work_orders"]]
        assert wo_id in draft_ids

        wo_before = client.get(f"/api/work-orders/{wo_id}").json()
        assert wo_before["status"] == "DRAFT"
        assert wo_before["reservations"] == []

        # 5. Approve via UI approval endpoint -> reserves parts atomically
        approve_res = client.post(
            f"/api/work-orders/{wo_id}/approve",
            json={"approved_by": "K. Nakamura (Shift Supervisor)"},
        )
        assert approve_res.status_code == 200
        approved_body = approve_res.json()
        assert approved_body["status"] == "APPROVED"
        assert len(approved_body["reservations"]) == 2
        assert approved_body["work_order"]["status"] == "APPROVED"

        # 6. Double-approval must be rejected with 409 Conflict
        dup_res = client.post(
            f"/api/work-orders/{wo_id}/approve",
            json={"approved_by": "K. Nakamura (Shift Supervisor)"},
        )
        assert dup_res.status_code == 409
    finally:
        app.dependency_overrides.clear()
        _SESSIONS.clear()
        _cleanup_wo(wo_id, {"SKF-7014": skf_before, "SR-402": sr_before})


def test_request_changes_leaves_parts_unreserved() -> None:
    wo_id = "WO-TEST-M6-CHG"
    _cleanup_wo(wo_id)
    client = TestClient(app)
    try:
        draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="Change request test",
            recommended_option="Option A",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
            execution_steps=[{"step": 1, "instruction": "LOTO E-12"}],
            sources=["INC-8821"],
            work_order_id=wo_id,
        )
        res = client.post(
            f"/api/work-orders/{wo_id}/request-changes",
            json={"requested_by": "M. Vasquez", "comment": "Check alternate FAG-B7014-C"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "CHANGES_REQUESTED"
        assert data["parts_reserved"] is False
        assert data["work_order"]["reservations"] == []
    finally:
        _cleanup_wo(wo_id)
