"""Unit tests for M2 agent tool functions."""

from __future__ import annotations

from sqlalchemy import delete

from backend.db.models import PartReservation, WorkOrder
from backend.db.session import SessionLocal
from backend.tools import (
    check_inventory,
    draft_work_order,
    find_approved_alternates,
    get_maintenance_history,
    get_supplier_lead_time,
    search_manuals,
)


def _cleanup_work_order(work_order_id: str) -> None:
    with SessionLocal() as session:
        session.execute(delete(PartReservation).where(PartReservation.work_order_id == work_order_id))
        session.execute(delete(WorkOrder).where(WorkOrder.id == work_order_id))
        session.commit()


def test_search_manuals_returns_sourced_passages() -> None:
    result = search_manuals("E-914 spindle overcurrent", machine="K-402")
    assert result["count"] >= 1
    assert len(result["sources"]) >= 1
    first = result["passages"][0]
    assert first["source_id"]
    assert first["title"]
    assert isinstance(first["page"], int)
    assert "E-914" in first["content"] or "E-914" in first["title"]


def test_get_maintenance_history_k402_e914() -> None:
    result = get_maintenance_history(machine_id="K-402", alarm_code="E-914")
    assert result["machine_found"] is True
    assert result["machine"]["id"] == "K-402"
    assert result["machine"]["location"] == "Bay 08-B"
    assert result["alarm"]["alarm_code"] == "E-914"
    assert result["alarm"]["sensor_readings"]["current_a"]["value"] == 84.2

    incident_numbers = [inc["incident_number"] for inc in result["incidents"]]
    assert 8821 in incident_numbers
    assert "INC-8821" in result["sources"]


def test_get_maintenance_history_unknown_machine() -> None:
    result = get_maintenance_history(machine_id="Z-999")
    assert result["machine_found"] is False
    assert result["machine"] is None
    assert result["count"] == 0


def test_check_inventory_skf_7014_and_oos_part() -> None:
    bearing = check_inventory("SKF-7014")
    assert bearing["found"] is True
    assert bearing["in_stock"] is True
    assert bearing["quantity_in_stock"] == 3
    assert bearing["warehouse_location"] == "Warehouse Bay 14-B"
    assert bearing["source_id"] == "INV-SKF-7014"

    oos = check_inventory("SKF-7014-HV")
    assert oos["found"] is True
    assert oos["in_stock"] is False
    assert oos["quantity_in_stock"] == 0


def test_find_approved_alternates_for_out_of_stock_part() -> None:
    result = find_approved_alternates("SKF-7014-HV")
    assert result["count"] >= 1
    alt = result["alternates"][0]
    assert alt["alternate_part_number"] == "NSK-7014-HV"
    assert alt["in_stock"] is True
    assert alt["quantity_in_stock"] > 0
    assert alt["approval_ref"]
    assert len(result["sources"]) >= 1


def test_get_supplier_lead_time() -> None:
    result = get_supplier_lead_time("SKF-7014")
    assert result["found"] is True
    assert result["supplier_id"] == "SUP-SKF"
    assert result["standard_lead_time_days"] > 0
    assert result["expedited_lead_time_hours"] > 0
    assert result["sources"] == ["SUP-SKF"]


def test_draft_work_order_creates_draft_record() -> None:
    wo_id = "WO-TEST-M2-TOOL"
    _cleanup_work_order(wo_id)
    try:
        result = draft_work_order(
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
                {"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)"},
                {"step": 2, "instruction": "Extract quick-release cartridge (72 Nm, Tool #PUL-402)"},
            ],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            work_order_id=wo_id,
        )
        assert result["work_order_id"] == wo_id
        assert result["status"] == "DRAFT"
        assert result["parts_reserved"] is False
        assert result["requires_human_approval"] is True
        assert "INC-8821" in result["sources"]
    finally:
        _cleanup_work_order(wo_id)
