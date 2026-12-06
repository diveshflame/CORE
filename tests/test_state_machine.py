"""Tests for M7.1 stateful recovery workflow, persistent checkpoints, v4 adapters, and hardened commit gate."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.agents import root_agent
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
from backend.app.services.work_order_approval import (
    approve_work_order,
    commit_work_order_and_reserve,
    expected_confirmation_phrase,
)
from backend.app.services.workflow_state import (
    ALLOWED_TRANSITIONS,
    InvalidStateTransitionError,
    WorkflowState,
    enforce_plan_citations,
    get_or_create_incident_session,
    run_parallel_retrieval,
    transition_session_state,
    validate_transition,
)
from backend.db.models import (
    AuditEvent,
    ConfirmationToken,
    IncidentSession,
    InventoryPart,
    PartReservation,
    WorkOrder,
)
from backend.db.session import SessionLocal, init_db
from backend.tools import AGENT_TOOLS, draft_work_order
from backend.tools.v4_adapters import (
    check_erp_inventory,
    create_draft_work_order,
    find_approved_alternates,
    get_cmms_history,
    get_supplier_lead_time,
    search_manuals_v4,
)

init_db()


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


def test_all_named_states_and_transition_validation() -> None:
    expected_states = {
        "IDLE",
        "INPUT",
        "CLARIFYING_CONTEXT",
        "PARALLEL_RETRIEVAL",
        "PLAN_SYNTHESIS",
        "DRAFT_STAGED",
        "CONFIRMATION_GATE",
        "CMMS_COMMITTED",
    }
    assert {s.value for s in WorkflowState} == expected_states
    assert set(ALLOWED_TRANSITIONS.keys()) == set(WorkflowState)

    # Permitted happy path
    path = [
        WorkflowState.IDLE,
        WorkflowState.INPUT,
        WorkflowState.CLARIFYING_CONTEXT,
        WorkflowState.PARALLEL_RETRIEVAL,
        WorkflowState.PLAN_SYNTHESIS,
        WorkflowState.DRAFT_STAGED,
        WorkflowState.CONFIRMATION_GATE,
        WorkflowState.CMMS_COMMITTED,
        WorkflowState.IDLE,
    ]
    for cur, nxt in zip(path, path[1:]):
        assert validate_transition(cur, nxt) == nxt

    # Disallowed jumps must be rejected
    invalid_pairs = [
        (WorkflowState.IDLE, WorkflowState.CMMS_COMMITTED),
        (WorkflowState.INPUT, WorkflowState.DRAFT_STAGED),
        (WorkflowState.CLARIFYING_CONTEXT, WorkflowState.DRAFT_STAGED),
        (WorkflowState.DRAFT_STAGED, WorkflowState.CMMS_COMMITTED),
        (WorkflowState.PLAN_SYNTHESIS, WorkflowState.CMMS_COMMITTED),
    ]
    for cur, nxt in invalid_pairs:
        with pytest.raises(InvalidStateTransitionError):
            validate_transition(cur, nxt)


def test_commit_service_never_registered_as_agent_tool() -> None:
    tool_names = [fn.__name__ for fn in AGENT_TOOLS]
    root_names = [getattr(t, "__name__", str(t)) for t in (root_agent.tools or [])]

    assert commit_work_order_and_reserve not in AGENT_TOOLS
    assert approve_work_order not in AGENT_TOOLS
    for name in (*tool_names, *root_names):
        lower = name.lower()
        assert "commit" not in lower
        assert not lower.startswith("approve")


def test_v4_tool_contract_adapters_and_parallel_retrieval() -> None:
    manual = search_manuals_v4("K-402", "E-914", "spindle overcurrent")
    assert manual["sop_id"] == "MAN-K402-E914"
    assert manual["loto_ref"] == "LOTO-E-12"
    assert manual["citation"]
    assert isinstance(manual["steps"], list)

    history = get_cmms_history("K-402", "E-914")
    assert len(history["incidents"]) >= 1
    assert history["prior_fix"]
    assert history["mttr_min"] == 35

    inv = check_erp_inventory("SKF-7014")
    assert inv["qty_in_stock"] == 3
    assert inv["warehouse_bin"] == "Warehouse Bay 14-B"
    assert inv["status"] == "IN_STOCK"

    alt = find_approved_alternates("SKF-7014-HV")
    assert alt["alt_part_no"] == "NSK-7014-HV"
    assert alt["cert_id"] == "ENG-ALT-2025-14"
    assert alt["qty_in_stock"] > 0

    sup = get_supplier_lead_time("SKF-7014")
    assert sup["vendor"]
    assert sup["lead_time_hrs"] > 0
    assert sup["expedite"] is True

    # Concurrent read-only retrieval
    parallel_res = asyncio.run(run_parallel_retrieval("K-402", "E-914", "spindle bearing seizure"))
    assert parallel_res["manuals"]["sop_id"] == "MAN-K402-E914"
    assert parallel_res["history"]["mttr_min"] == 35
    assert "SKF-7014" in parallel_res["inventory"]
    assert len(parallel_res["sources"]) >= 3

    # Citation boundary rejects empty citations
    check_empty = enforce_plan_citations([])
    assert check_empty["sufficient_evidence"] is False
    assert check_empty["reason"]


def test_checkpoint_persists_across_restart_and_clarification_state() -> None:
    sid_clarify = "sess-m71-clarify"
    sid_full = "sess-m71-full"
    wo_id = "WO-M71-PERSIST"
    _cleanup([wo_id], [sid_clarify, sid_full])

    async def clarify_runner(message: str, session_id: str | None = None, user_id: str = "tech") -> AgentTurnResult:
        return AgentTurnResult(
            session_id=session_id or sid_clarify,
            reply="Which alarm code is displayed on CNC K-402?",
            needs_clarification=True,
            plan=None,
            tool_calls=[],
            sources=[],
            elapsed_ms=50,
        )

    async def full_runner(message: str, session_id: str | None = None, user_id: str = "tech") -> AgentTurnResult:
        draft = draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="K-402 express bearing swap",
            recommended_option="Option A: Express bearing assembly replacement",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
            execution_steps=[{"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)"}],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            work_order_id=wo_id,
            session_id=session_id,
        )
        plan = RecoveryPlan(
            machine_id="K-402",
            alarm_code="E-914",
            finding="Matches incident #8821.",
            matched_incident_number=8821,
            recommended_option="Option A: Express bearing assembly replacement",
            estimated_recovery_min=35,
            confidence_pct=94,
            loto_procedure_id="E-12",
            parts=[RecoveryPart(part_number="SKF-7014", name="Bearing", quantity=1, in_stock=True)],
            options_compared=[
                RecoveryOption(
                    name="Option A",
                    summary="Modular swap",
                    estimated_recovery_min=35,
                    recommended=True,
                )
            ],
            steps=[ExecutionStep(step=1, instruction="Zero-energy verification (LOTO #E-12)")],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            draft_work_order_id=draft["draft_wo_id"],
        )
        return AgentTurnResult(
            session_id=session_id or sid_full,
            reply="Staged DRAFT work order for confirmation.",
            plan=plan,
            tool_calls=[ToolCallRecord(name="draft_work_order", response=draft)],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            elapsed_ms=120,
        )

    client = TestClient(app)
    try:
        # 1. Clarification enters CLARIFYING_CONTEXT without creating any work order
        app.dependency_overrides[get_agent_runner] = lambda: clarify_runner
        r1 = client.post("/api/incidents/chat", json={"session_id": sid_clarify, "message": "K-402 stopped."})
        assert r1.status_code == 200
        assert r1.json()["state"] == WorkflowState.CLARIFYING_CONTEXT.value
        assert r1.json()["draft_work_order"] is None

        # 2. Full incident transitions through to CONFIRMATION_GATE and persists checkpoint
        app.dependency_overrides[get_agent_runner] = lambda: full_runner
        r2 = client.post("/api/incidents/chat", json={"session_id": sid_full, "message": "K-402 Alarm E-914"})
        assert r2.status_code == 200
        body = r2.json()
        assert body["state"] == WorkflowState.CONFIRMATION_GATE.value
        assert body["confirmation_token"]
        assert body["expected_confirmation_phrase"] == f"Confirm {wo_id}"

        # 3. Simulate API restart by clearing in-memory cache; GET must reload from PostgreSQL
        _SESSIONS.clear()
        reloaded = client.get(f"/api/incidents/{sid_full}")
        assert reloaded.status_code == 200
        reloaded_body = reloaded.json()
        assert reloaded_body["state"] == WorkflowState.CONFIRMATION_GATE.value
        assert reloaded_body["draft_work_order"]["id"] == wo_id
        assert reloaded_body["plan"]["matched_incident_number"] == 8821
    finally:
        app.dependency_overrides.clear()
        _SESSIONS.clear()
        _cleanup([wo_id], [sid_clarify, sid_full])


def test_token_validation_negative_cases_and_spoken_commit() -> None:
    wo_a = "WO-M71-TOKA"
    wo_b = "WO-M71-TOKB"
    sid = "sess-m71-spoken"
    with SessionLocal() as db:
        skf_before = db.get(InventoryPart, "SKF-7014").quantity_reserved
        sr_before = db.get(InventoryPart, "SR-402").quantity_reserved

    _cleanup([wo_a, wo_b], [sid], {"SKF-7014": skf_before, "SR-402": sr_before})

    client = TestClient(app)
    try:
        # Prepare a persisted session in CONFIRMATION_GATE
        with SessionLocal() as db:
            sess = get_or_create_incident_session(db, sid, asset_id="K-402", alarm_code="E-914")
            for st in (
                WorkflowState.INPUT,
                WorkflowState.PARALLEL_RETRIEVAL,
                WorkflowState.PLAN_SYNTHESIS,
                WorkflowState.DRAFT_STAGED,
                WorkflowState.CONFIRMATION_GATE,
            ):
                transition_session_state(db, sess, st)
            sess.draft_wo_id = wo_a
            db.commit()

        draft_a = create_draft_work_order(
            asset_id="K-402",
            priority="P1",
            loto_id="E-12",
            parts=[{"part_no": "SKF-7014", "quantity": 1}, {"part_no": "SR-402", "quantity": 1}],
            sources=["INC-8821", "LOTO-E-12", "INV-SKF-7014"],
            work_order_id=wo_a,
            session_id=sid,
        )
        draft_b = create_draft_work_order(
            asset_id="K-402",
            priority="P1",
            loto_id="E-12",
            parts=[{"part_no": "SKF-7014", "quantity": 1}],
            sources=["INC-8821", "LOTO-E-12"],
            work_order_id=wo_b,
        )
        token_a = draft_a["confirmation_token"]
        token_b = draft_b["confirmation_token"]
        assert draft_a["status"] == "DRAFT"

        # Raw token must NOT be stored plaintext in confirmation_tokens or audit_events
        with SessionLocal() as db:
            tok_row = db.scalar(select(ConfirmationToken).where(ConfirmationToken.draft_wo_id == wo_a))
            assert tok_row is not None
            assert tok_row.token_hash != token_a
            audits = db.scalars(select(AuditEvent).where(AuditEvent.work_order_id == wo_a)).all()
            assert all(token_a not in str(ev.details) for ev in audits)

        # 1. Missing token rejected
        r_no_tok = client.post(
            f"/api/work-orders/{wo_a}/commit",
            json={"auth_mode": "SPOKEN_TOKEN", "spoken_phrase": f"Confirm {wo_a}"},
        )
        assert r_no_tok.status_code == 409

        # 2. Wrong token rejected
        r_bad_tok = client.post(
            f"/api/work-orders/{wo_a}/commit",
            json={"auth_mode": "SPOKEN_TOKEN", "token": "wrong-token", "spoken_phrase": f"Confirm {wo_a}"},
        )
        assert r_bad_tok.status_code == 409

        # 3. Token belonging to another draft rejected
        r_wrong_draft = client.post(
            f"/api/work-orders/{wo_a}/commit",
            json={"auth_mode": "SPOKEN_TOKEN", "token": token_b, "spoken_phrase": f"Confirm {wo_a}"},
        )
        assert r_wrong_draft.status_code == 409

        # 4. Ambiguous / partial spoken phrase rejected (work order stays DRAFT)
        for ambiguous in ("yes", "confirm", f"maybe confirm {wo_a}", "go ahead"):
            r_amb = client.post(
                f"/api/work-orders/{wo_a}/commit",
                json={"auth_mode": "SPOKEN_TOKEN", "token": token_a, "spoken_phrase": ambiguous},
            )
            assert r_amb.status_code == 409

        # 5. Model-generated auth mode / actor rejected
        r_model = client.post(
            f"/api/work-orders/{wo_a}/commit",
            json={"auth_mode": "AGENT", "token": token_a, "approved_by": "C.O.R.E."},
        )
        assert r_model.status_code == 409

        # 6. LOTO prerequisite gate rejects commit until acknowledged
        r_no_loto = client.post(
            f"/api/work-orders/{wo_a}/commit",
            json={
                "auth_mode": "SPOKEN_TOKEN",
                "token": token_a,
                "spoken_phrase": expected_confirmation_phrase(wo_a),
                "session_id": sid,
                "require_loto_ack": True,
            },
        )
        assert r_no_loto.status_code == 409

        r_loto_ack = client.post(
            f"/api/incidents/{sid}/loto-ack",
            json={"acknowledged_by": "M. Vasquez (#4091)", "loto_procedure_id": "E-12"},
        )
        assert r_loto_ack.status_code == 200
        assert r_loto_ack.json()["loto_acknowledged"] is True

        # 7. Valid spoken phrase + token commits atomically and transitions session -> CMMS_COMMITTED
        r_ok = client.post(
            f"/api/work-orders/{wo_a}/commit",
            json={
                "auth_mode": "SPOKEN_TOKEN",
                "token": token_a,
                "spoken_phrase": f"Confirm {wo_a}",
                "approved_by": "M. Vasquez (#4091)",
                "session_id": sid,
                "require_loto_ack": True,
            },
        )
        assert r_ok.status_code == 200
        ok_body = r_ok.json()
        assert ok_body["wo_id"] == wo_a
        assert ok_body["status"] == "COMMITTED"
        assert len(ok_body["reservation_ids"]) == 2
        assert ok_body["idempotent_replay"] is False

        with SessionLocal() as db:
            assert db.get(InventoryPart, "SKF-7014").quantity_reserved == skf_before + 1
            assert db.get(InventoryPart, "SR-402").quantity_reserved == sr_before + 1
            assert db.get(IncidentSession, sid).state == WorkflowState.CMMS_COMMITTED.value

        # 8. Reused token must be rejected
        r_reused = client.post(
            f"/api/work-orders/{wo_a}/commit",
            json={"auth_mode": "SPOKEN_TOKEN", "token": token_a, "spoken_phrase": f"Confirm {wo_a}"},
        )
        assert r_reused.status_code == 409

        # 9. Idempotent commit replay (without replaying used token) returns existing result without double-reserving
        replay = commit_work_order_and_reserve(
            draft_wo_id=wo_a,
            auth_mode="UI_APPROVAL",
            approved_by="K. Nakamura (Shift Supervisor)",
            require_token_for_ui=False,
            idempotent=True,
        )
        assert replay["idempotent_replay"] is True
        assert replay["reservation_ids"] == ok_body["reservation_ids"]
        with SessionLocal() as db:
            assert db.get(InventoryPart, "SKF-7014").quantity_reserved == skf_before + 1
            commit_audits = db.scalars(
                select(AuditEvent).where(
                    AuditEvent.work_order_id == wo_a,
                    AuditEvent.event_type == "WORK_ORDER_COMMITTED",
                )
            ).all()
            assert len(commit_audits) == 1

        # 10. Expired token on draft B is rejected
        with SessionLocal() as db:
            tok_b_row = db.scalar(select(ConfirmationToken).where(ConfirmationToken.draft_wo_id == wo_b))
            assert tok_b_row is not None
            tok_b_row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
            db.commit()

        r_exp = client.post(
            f"/api/work-orders/{wo_b}/commit",
            json={"auth_mode": "SPOKEN_TOKEN", "token": token_b, "spoken_phrase": f"Confirm {wo_b}"},
        )
        assert r_exp.status_code == 409

        # 11. Audit endpoint returns persisted events (draft, ambiguous, commit, reservations)
        audit_res = client.get(f"/api/work-orders/{wo_a}/audit")
        assert audit_res.status_code == 200
        event_types = {ev["event_type"] for ev in audit_res.json()["events"]}
        assert "DRAFT_CREATED" in event_types
        assert "TOKEN_ISSUED" in event_types
        assert "CONFIRMATION_AMBIGUOUS" in event_types
        assert "WORK_ORDER_COMMITTED" in event_types
        assert "PART_RESERVED" in event_types
    finally:
        _cleanup([wo_a, wo_b], [sid], {"SKF-7014": skf_before, "SR-402": sr_before})


def test_atomic_rollback_on_partial_inventory_failure() -> None:
    wo_id = "WO-M71-ROLLBK"
    with SessionLocal() as db:
        skf_before = db.get(InventoryPart, "SKF-7014").quantity_reserved
        oos_before = db.get(InventoryPart, "SKF-7014-HV").quantity_reserved

    _cleanup([wo_id], restore_reserved={"SKF-7014": skf_before, "SKF-7014-HV": oos_before})

    try:
        draft = create_draft_work_order(
            asset_id="K-402",
            priority="P1",
            loto_id="E-12",
            # First part is in stock (3), second part is out of stock (0) -> must roll back BOTH!
            parts=[{"part_no": "SKF-7014", "quantity": 1}, {"part_no": "SKF-7014-HV", "quantity": 1}],
            sources=["INC-8821", "LOTO-E-12"],
            work_order_id=wo_id,
        )
        with pytest.raises(ValueError, match="Insufficient available stock"):
            commit_work_order_and_reserve(
                draft_wo_id=wo_id,
                auth_mode="UI_APPROVAL",
                token=draft["confirmation_token"],
                approved_by="K. Nakamura (Shift Supervisor)",
            )

        # Verify complete rollback: WO still DRAFT, 0 reservations, SKF-7014 reserved count unchanged
        with SessionLocal() as db:
            wo_db = db.get(WorkOrder, wo_id)
            assert wo_db is not None
            assert wo_db.status == "DRAFT"
            assert wo_db.approved_at is None
            res_rows = db.scalars(select(PartReservation).where(PartReservation.work_order_id == wo_id)).all()
            assert res_rows == []
            assert db.get(InventoryPart, "SKF-7014").quantity_reserved == skf_before
            assert db.get(InventoryPart, "SKF-7014-HV").quantity_reserved == oos_before
    finally:
        _cleanup([wo_id], restore_reserved={"SKF-7014": skf_before, "SKF-7014-HV": oos_before})
