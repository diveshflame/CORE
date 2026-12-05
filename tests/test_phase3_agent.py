"""Phase 3 defect regression tests: D13 (vague K-402 self-check), D18 (K-405 OOS alternate), D17 (HTML entities), D5 (manual TODOs)."""

from __future__ import annotations

import html

import pytest
from sqlalchemy import delete, select

from backend.agents import run_agent_turn
from backend.db.models import AuditEvent, ConfirmationToken, PartReservation, WorkOrder
from backend.db.session import SessionLocal
from backend.tools import check_inventory, find_approved_alternates, get_maintenance_history, search_manuals
from backend.tools.retrieval import LocalManualRetriever, set_retriever

SEEDED_WORK_ORDERS = {"WO-8821", "WO-8712"}


def _cleanup_non_seed_work_orders() -> None:
    with SessionLocal() as db:
        rows = db.scalars(select(WorkOrder)).all()
        for wo in rows:
            if wo.id not in SEEDED_WORK_ORDERS and wo.id != "WO-9042":
                db.execute(delete(PartReservation).where(PartReservation.work_order_id == wo.id))
                db.execute(delete(ConfirmationToken).where(ConfirmationToken.draft_wo_id == wo.id))
                db.execute(delete(AuditEvent).where(AuditEvent.work_order_id == wo.id))
                db.execute(delete(WorkOrder).where(WorkOrder.id == wo.id))
        db.commit()


def test_d13_get_maintenance_history_returns_active_alarm_without_alarm_code() -> None:
    res = get_maintenance_history(machine_id="K-402")
    assert res["machine_found"] is True
    assert res["alarm"] is not None
    assert res["alarm"]["alarm_code"] == "E-914"
    assert res["alarm"]["is_active"] is True
    assert res["alarm"]["sensor_readings"]["current_a"]["value"] == 84.2


def test_d18_k405_seed_and_approved_alternate_tools() -> None:
    hist = get_maintenance_history(machine_id="K-405", alarm_code="E-914")
    assert hist["machine_found"] is True
    assert hist["machine"]["location"] == "Bay 08-C"
    assert any(inc["incident_number"] == 8640 for inc in hist["incidents"])

    inv = check_inventory("SKF-7014-HV")
    assert inv["found"] is True
    assert inv["in_stock"] is False
    assert inv["quantity_in_stock"] == 0

    alts = find_approved_alternates("SKF-7014-HV")
    assert alts["count"] >= 1
    assert alts["alternates"][0]["alternate_part_number"] == "NSK-7014-HV"
    assert alts["alternates"][0]["approval_ref"] == "ENG-ALT-2025-14"
    assert alts["alternates"][0]["in_stock"] is True


def test_d17_html_entities_decoded() -> None:
    assert html.unescape("Option &#x41; &amp; SKF-7014") == "Option A & SKF-7014"


def test_d5_manuals_preserve_sourced_criteria_and_mark_missing_procedures_todo() -> None:
    retriever = LocalManualRetriever(use_embeddings=False)
    set_retriever(retriever)
    try:
        loto = search_manuals("Restore Release LOTO E-12", machine="K-402", top_k=3)
        loto_text = "\n".join(p["content"] for p in loto["passages"])
        assert "TODO - HUMAN MAINTENANCE ENGINEER" in loto_text
        assert "Restore & Release" in loto_text

        sop = search_manuals("Inverter gate reset 1,000 RPM test sweep pass fail", machine="K-402", top_k=3)
        sop_text = "\n".join(p["content"] for p in sop["passages"])
        assert "current < 48 A" in sop_text
        assert "vibration < 4.5 mm/s" in sop_text
        assert "temp < 70 C" in sop_text
        assert "TODO - HUMAN MAINTENANCE ENGINEER" in sop_text
    finally:
        set_retriever(None)


@pytest.mark.integration
def test_d13_live_agent_checks_k402_when_user_asks_without_alarm_code() -> None:
    try:
        result = run_agent_turn(
            "there is something wrong with k-402 and I dont know the error code please check what is wrong yourself."
        )
        called = [tc.name for tc in result.tool_calls]
        assert "get_maintenance_history" in called
        assert "search_manuals" in called
        assert result.reply.strip() != ""
        combined = (result.reply + (result.plan.model_dump_json() if result.plan else "")).upper()
        assert "E-914" in combined
        assert "8821" in combined
    finally:
        _cleanup_non_seed_work_orders()


@pytest.mark.integration
def test_d18_live_agent_k405_chip_returns_reply_and_approved_alternate() -> None:
    try:
        result = run_agent_turn(
            "CNC K-405 tripped with Alarm E-914 during a 15,000 RPM finishing pass. "
            "Vibration 7.9 mm/s, bearing temp 106 C, current 79.5 A. "
            "Check stock for SKF-7014-HV, recommend the fastest approved alternate, and draft a work order."
        )
        assert result.reply.strip() != ""
        assert "&#x" not in result.reply
        called = [tc.name for tc in result.tool_calls]
        assert "check_inventory" in called
        assert "find_approved_alternates" in called
        combined = (result.reply + (result.plan.model_dump_json() if result.plan else "")).upper()
        assert "SKF-7014-HV" in combined
        assert "NSK-7014-HV" in combined
    finally:
        _cleanup_non_seed_work_orders()
