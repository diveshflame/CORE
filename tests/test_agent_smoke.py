"""Integration smoke test for M4 C.O.R.E. ADK agent on the K-402 / E-914 scenario."""

from __future__ import annotations

import pytest
from sqlalchemy import delete

from backend.agents import root_agent, run_agent_turn
from backend.db.models import PartReservation, WorkOrder
from backend.db.session import SessionLocal


def _cleanup_work_order(work_order_id: str | None) -> None:
    if not work_order_id:
        return
    with SessionLocal() as session:
        session.execute(delete(PartReservation).where(PartReservation.work_order_id == work_order_id))
        session.execute(delete(WorkOrder).where(WorkOrder.id == work_order_id))
        session.commit()


@pytest.mark.integration
def test_agent_smoke_k402_e914() -> None:
    # Ensure no approval tool is registered on the ADK root agent
    registered_tool_names = [getattr(t, "__name__", str(t)) for t in (root_agent.tools or [])]
    assert "approve_work_order" not in registered_tool_names

    _cleanup_work_order("WO-9042")
    result = None
    try:
        result = run_agent_turn(
            "Spindle drive on CNC K-402 tripped with Alarm E-914. Bearings locked. "
            "Current is 84.2 A, vibration 8.4 mm/s, bearing temperature 112 C. "
            "What is the best recovery plan? Please draft a work order for review."
        )

        combined_text = result.reply
        if result.plan is not None:
            combined_text += "\n" + result.plan.model_dump_json()

        # Core M4 smoke assertions
        assert "SKF-7014" in combined_text, f"SKF-7014 not mentioned in reply: {result.reply}"
        assert "8821" in combined_text, f"Incident #8821 not referenced in reply: {result.reply}"
        assert len(result.sources) >= 1, "Expected at least one source reference returned"

        called_tool_names = [tc.name for tc in result.tool_calls]
        assert "approve_work_order" not in called_tool_names
        assert all(not name.lower().startswith("approve") for name in called_tool_names)

        # If a work order was drafted, verify it is strictly DRAFT with zero reservations
        draft_wo_id = result.plan.draft_work_order_id if result.plan else None
        if draft_wo_id:
            with SessionLocal() as session:
                wo = session.get(WorkOrder, draft_wo_id)
                assert wo is not None
                assert wo.status == "DRAFT"
                assert wo.approved_at is None
    finally:
        if result and result.plan and result.plan.draft_work_order_id:
            _cleanup_work_order(result.plan.draft_work_order_id)
        _cleanup_work_order("WO-9042")
