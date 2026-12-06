"""Explicit stateful recovery workflow and concurrent read-only retrieval orchestration.

Preserves all named states from the v4 submission:
IDLE -> INPUT -> CLARIFYING_CONTEXT -> PARALLEL_RETRIEVAL -> PLAN_SYNTHESIS
     -> DRAFT_STAGED -> CONFIRMATION_GATE -> CMMS_COMMITTED
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from sqlalchemy.orm import Session

from backend.db.models import AuditEvent, IncidentSession


class WorkflowState(str, Enum):
    """Named recovery workflow states from the v4 proposal."""

    IDLE = "IDLE"
    INPUT = "INPUT"
    CLARIFYING_CONTEXT = "CLARIFYING_CONTEXT"
    PARALLEL_RETRIEVAL = "PARALLEL_RETRIEVAL"
    PLAN_SYNTHESIS = "PLAN_SYNTHESIS"
    DRAFT_STAGED = "DRAFT_STAGED"
    CONFIRMATION_GATE = "CONFIRMATION_GATE"
    CMMS_COMMITTED = "CMMS_COMMITTED"


ALLOWED_TRANSITIONS: dict[WorkflowState, frozenset[WorkflowState]] = {
    WorkflowState.IDLE: frozenset({WorkflowState.INPUT}),
    WorkflowState.INPUT: frozenset({WorkflowState.CLARIFYING_CONTEXT, WorkflowState.PARALLEL_RETRIEVAL}),
    WorkflowState.CLARIFYING_CONTEXT: frozenset(
        {WorkflowState.CLARIFYING_CONTEXT, WorkflowState.PARALLEL_RETRIEVAL}
    ),
    WorkflowState.PARALLEL_RETRIEVAL: frozenset(
        {WorkflowState.PLAN_SYNTHESIS, WorkflowState.CLARIFYING_CONTEXT}
    ),
    WorkflowState.PLAN_SYNTHESIS: frozenset(
        {WorkflowState.DRAFT_STAGED, WorkflowState.CLARIFYING_CONTEXT, WorkflowState.PLAN_SYNTHESIS}
    ),
    WorkflowState.DRAFT_STAGED: frozenset(
        {WorkflowState.CONFIRMATION_GATE, WorkflowState.PLAN_SYNTHESIS}
    ),
    WorkflowState.CONFIRMATION_GATE: frozenset(
        {WorkflowState.CMMS_COMMITTED, WorkflowState.PLAN_SYNTHESIS, WorkflowState.CONFIRMATION_GATE}
    ),
    WorkflowState.CMMS_COMMITTED: frozenset({WorkflowState.IDLE}),
}


class InvalidStateTransitionError(ValueError):
    """Raised when a workflow state transition violates ALLOWED_TRANSITIONS."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def record_audit_event(
    db: Session,
    event_type: str,
    *,
    session_id: str | None = None,
    work_order_id: str | None = None,
    actor: str | None = None,
    auth_mode: str | None = None,
    outcome: str = "SUCCESS",
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    """Append a sanitized audit event to the current DB session (never logs raw tokens)."""
    sanitized: dict[str, Any] = {}
    for key, val in (details or {}).items():
        if "token" in key.lower() and key.lower() not in ("token_status", "token_id"):
            continue
        sanitized[key] = val

    event = AuditEvent(
        event_type=event_type,
        session_id=session_id,
        work_order_id=work_order_id,
        actor=actor,
        auth_mode=auth_mode,
        outcome=outcome,
        details=sanitized,
    )
    db.add(event)
    return event


def validate_transition(current: WorkflowState | str, target: WorkflowState | str) -> WorkflowState:
    """Validate that moving from current -> target is permitted by ALLOWED_TRANSITIONS."""
    cur_state = WorkflowState(current)
    tgt_state = WorkflowState(target)
    if tgt_state not in ALLOWED_TRANSITIONS[cur_state]:
        raise InvalidStateTransitionError(
            f"Invalid workflow state transition: {cur_state.value} -> {tgt_state.value}"
        )
    return tgt_state


def transition_session_state(
    db: Session,
    session_record: IncidentSession,
    target: WorkflowState | str,
    *,
    actor: str = "SYSTEM",
    details: dict[str, Any] | None = None,
) -> IncidentSession:
    """Validate and apply a state transition on a persisted IncidentSession checkpoint."""
    previous = WorkflowState(session_record.state)
    next_state = validate_transition(previous, target)
    session_record.state = next_state.value
    session_record.updated_at = _utcnow()
    record_audit_event(
        db,
        "STATE_TRANSITION",
        session_id=session_record.session_id,
        work_order_id=session_record.draft_wo_id,
        actor=actor,
        outcome="SUCCESS",
        details={"from_state": previous.value, "to_state": next_state.value, **(details or {})},
    )
    return session_record


def get_or_create_incident_session(
    db: Session,
    session_id: str,
    *,
    asset_id: str | None = None,
    alarm_code: str | None = None,
) -> IncidentSession:
    """Load an existing persisted checkpoint from PostgreSQL or create a new IDLE checkpoint."""
    existing = db.get(IncidentSession, session_id)
    if existing is not None:
        return existing

    now = _utcnow()
    record = IncidentSession(
        session_id=session_id,
        asset_id=asset_id.strip().upper() if asset_id else None,
        alarm_code=alarm_code.strip().upper() if alarm_code else None,
        state=WorkflowState.IDLE.value,
        messages=[],
        sources=[],
        tool_calls=[],
        started_at=now,
        updated_at=now,
    )
    db.add(record)
    db.flush()
    return record


def enforce_plan_citations(plan_sources: list[str] | None) -> dict[str, Any]:
    """Ensure every recommended plan has verifiable source references.

    Returns an explicit insufficient-evidence result rather than inventing citations.
    """
    cleaned = [str(s).strip() for s in (plan_sources or []) if str(s).strip()]
    if not cleaned:
        return {
            "sufficient_evidence": False,
            "sources": [],
            "reason": (
                "Insufficient verifiable evidence: no manual, LOTO, maintenance history, or "
                "inventory source citations were found for this recommendation."
            ),
        }
    return {
        "sufficient_evidence": True,
        "sources": list(dict.fromkeys(cleaned)),
        "reason": None,
    }


async def run_parallel_retrieval(
    machine_id: str,
    alarm_code: str,
    query: str,
    part_numbers: list[str] | None = None,
) -> dict[str, Any]:
    """Execute read-only retrieval tools concurrently via asyncio.to_thread + asyncio.gather."""
    from backend.tools.v4_adapters import (
        check_erp_inventory,
        find_approved_alternates,
        get_cmms_history,
        get_supplier_lead_time,
        search_manuals_v4,
    )

    manuals_task = asyncio.to_thread(search_manuals_v4, machine_id, alarm_code, query)
    history_task = asyncio.to_thread(get_cmms_history, machine_id, alarm_code)
    manuals_res, history_res = await asyncio.gather(manuals_task, history_task)

    parts = list(part_numbers or [])
    if not parts:
        for inc in history_res.get("incidents", []):
            for p in inc.get("parts_used", []):
                if p not in parts:
                    parts.append(p)

    inventory_results: dict[str, Any] = {}
    alternates_results: dict[str, Any] = {}
    supplier_results: dict[str, Any] = {}

    if parts:
        inv_tasks = [asyncio.to_thread(check_erp_inventory, p) for p in parts]
        alt_tasks = [asyncio.to_thread(find_approved_alternates, p) for p in parts]
        sup_tasks = [asyncio.to_thread(get_supplier_lead_time, p) for p in parts]
        inv_list, alt_list, sup_list = await asyncio.gather(
            asyncio.gather(*inv_tasks),
            asyncio.gather(*alt_tasks),
            asyncio.gather(*sup_tasks),
        )
        for p, inv, alt, sup in zip(parts, inv_list, alt_list, sup_list):
            inventory_results[p] = inv
            alternates_results[p] = alt
            supplier_results[p] = sup

    all_sources: list[str] = []
    for block in [manuals_res, history_res, *inventory_results.values(), *alternates_results.values(), *supplier_results.values()]:
        if isinstance(block, dict):
            for s in block.get("sources", []) or []:
                if s and s not in all_sources:
                    all_sources.append(s)

    return {
        "machine_id": machine_id,
        "alarm_code": alarm_code,
        "manuals": manuals_res,
        "history": history_res,
        "inventory": inventory_results,
        "alternates": alternates_results,
        "suppliers": supplier_results,
        "sources": all_sources,
    }
