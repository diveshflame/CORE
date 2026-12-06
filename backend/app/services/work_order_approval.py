"""Hardened human-in-the-loop work order approval and atomic commit service.

CRITICAL SAFETY BOUNDARY:
`commit_work_order_and_reserve` and `approve_work_order` are exposed ONLY through
backend-controlled FastAPI endpoints and MUST NEVER be registered as ADK agent tools.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.services.workflow_state import (
    WorkflowState,
    record_audit_event,
    transition_session_state,
)
from backend.db.models import (
    ConfirmationToken,
    IncidentSession,
    InventoryPart,
    PartReservation,
    WorkOrder,
)
from backend.db.session import SessionLocal

DEFAULT_TOKEN_TTL_SECONDS = 900  # 15 minutes
VALID_AUTH_MODES = frozenset({"SPOKEN_TOKEN", "UI_APPROVAL"})
DISALLOWED_ACTOR_NAMES = frozenset({"c.o.r.e.", "core", "agent", "llm", "model", "ai", "assistant"})
_WHITESPACE_RE = re.compile(r"\s+")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _normalize_phrase(phrase: str) -> str:
    cleaned = _WHITESPACE_RE.sub(" ", phrase.strip().lower())
    return cleaned.rstrip(".!,")


def expected_confirmation_phrase(draft_wo_id: str) -> str:
    """Return the canonical spoken confirmation phrase tied to a specific draft work order."""
    return f"Confirm {draft_wo_id.strip().upper()}"


def issue_confirmation_token(
    db: Session,
    draft_wo_id: str,
    *,
    session_id: str | None = None,
    ttl_seconds: int = DEFAULT_TOKEN_TTL_SECONDS,
) -> tuple[str, ConfirmationToken]:
    """Generate a cryptographically unpredictable one-time confirmation token.

    Stores only the SHA-256 verifier hash in PostgreSQL; returns `(raw_token, token_record)`.
    """
    norm_wo = draft_wo_id.strip().upper()
    now = _utcnow()

    # Revoke any prior active tokens for the same draft so only the latest token is valid
    prior_active = db.scalars(
        select(ConfirmationToken).where(
            ConfirmationToken.draft_wo_id == norm_wo,
            ConfirmationToken.status == "ACTIVE",
        )
    ).all()
    for prior in prior_active:
        prior.status = "REVOKED"

    raw_token = secrets.token_urlsafe(32)
    token_record = ConfirmationToken(
        draft_wo_id=norm_wo,
        session_id=session_id,
        token_hash=_hash_token(raw_token),
        expected_phrase=expected_confirmation_phrase(norm_wo),
        status="ACTIVE",
        issued_at=now,
        expires_at=now + timedelta(seconds=max(1, int(ttl_seconds))),
        used_at=None,
    )
    db.add(token_record)
    db.flush()

    record_audit_event(
        db,
        "TOKEN_ISSUED",
        session_id=session_id,
        work_order_id=norm_wo,
        actor="SYSTEM",
        auth_mode="AGENT_DRAFT",
        outcome="SUCCESS",
        details={
            "token_id": token_record.id,
            "expected_phrase": token_record.expected_phrase,
            "expires_at": token_record.expires_at.isoformat(),
        },
    )
    return raw_token, token_record


def _record_rejection(
    work_order_id: str,
    *,
    event_type: str,
    reason: str,
    auth_mode: str | None,
    actor: str | None,
    session_id: str | None,
) -> None:
    """Persist a rejection audit event in an independent session so it survives rollback."""
    with SessionLocal() as audit_db:
        record_audit_event(
            audit_db,
            event_type,
            session_id=session_id,
            work_order_id=work_order_id,
            actor=actor,
            auth_mode=auth_mode,
            outcome="REJECTED",
            details={"reason": reason},
        )
        audit_db.commit()


def _validate_token(
    db: Session,
    draft_wo_id: str,
    raw_token: str | None,
    *,
    now: datetime,
) -> ConfirmationToken:
    if not raw_token or not raw_token.strip():
        raise ValueError("Confirmation token is required.")

    token_rec = db.scalar(
        select(ConfirmationToken).where(ConfirmationToken.token_hash == _hash_token(raw_token.strip()))
    )
    if token_rec is None:
        raise ValueError("Invalid confirmation token.")
    if token_rec.draft_wo_id != draft_wo_id:
        raise ValueError(
            f"Confirmation token does not match draft work order '{draft_wo_id}'."
        )
    if token_rec.status == "USED":
        raise ValueError("Confirmation token has already been used.")
    if token_rec.status != "ACTIVE":
        raise ValueError(f"Confirmation token is not active (status='{token_rec.status}').")

    expires_at = token_rec.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if now > expires_at:
        token_rec.status = "EXPIRED"
        db.commit()
        raise ValueError("Confirmation token has expired.")

    return token_rec


def commit_work_order_and_reserve(
    draft_wo_id: str,
    auth_mode: str,
    token: str | None = None,
    *,
    spoken_phrase: str | None = None,
    approved_by: str | None = None,
    session_id: str | None = None,
    require_token_for_ui: bool = True,
    require_loto_ack: bool = False,
    idempotent: bool = True,
    session: Session | None = None,
) -> dict[str, Any]:
    """Backend-only atomic commit and part reservation service.

    Supports two authorization modes:
    - `SPOKEN_TOKEN`: requires exact spoken phrase (`Confirm <WO-ID>`) AND valid one-time token.
    - `UI_APPROVAL`: requires explicit human approver identity (and valid token when `require_token_for_ui=True`).

    Model-generated or unrestricted authorization modes are strictly rejected.
    """
    norm_wo = draft_wo_id.strip().upper()
    norm_mode = (auth_mode or "").strip().upper()
    actor = (approved_by or "").strip()

    if norm_mode not in VALID_AUTH_MODES:
        reason = f"Unsupported or unauthorized auth_mode '{auth_mode}'. Must be SPOKEN_TOKEN or UI_APPROVAL."
        _record_rejection(
            norm_wo,
            event_type="CONFIRMATION_FAILED",
            reason=reason,
            auth_mode=norm_mode or None,
            actor=actor or None,
            session_id=session_id,
        )
        raise ValueError(reason)

    if actor and actor.lower() in DISALLOWED_ACTOR_NAMES:
        reason = f"Model/agent actor '{actor}' is not permitted to authorize work order commits."
        _record_rejection(
            norm_wo,
            event_type="CONFIRMATION_FAILED",
            reason=reason,
            auth_mode=norm_mode,
            actor=actor,
            session_id=session_id,
        )
        raise ValueError(reason)

    if norm_mode == "UI_APPROVAL" and not actor:
        raise ValueError("approved_by must be a non-empty human approver name.")

    effective_actor = actor or "Verified Spoken Technician"

    owns_session = session is None
    db = SessionLocal() if owns_session else session
    assert db is not None

    try:
        wo = db.get(WorkOrder, norm_wo)
        if wo is None:
            raise LookupError(f"Work order '{draft_wo_id}' not found.")

        now = _utcnow()

        # Check for reused token explicitly BEFORE idempotency short-circuit so token replay is always rejected
        if token and token.strip():
            existing_tok = db.scalar(
                select(ConfirmationToken).where(
                    ConfirmationToken.token_hash == _hash_token(token.strip())
                )
            )
            if existing_tok is not None and existing_tok.status == "USED":
                reason = "Confirmation token has already been used."
                _record_rejection(
                    norm_wo,
                    event_type="CONFIRMATION_FAILED",
                    reason=reason,
                    auth_mode=norm_mode,
                    actor=effective_actor,
                    session_id=session_id,
                )
                raise ValueError(reason)

        # Idempotent replay handling when already committed/approved
        if wo.status in ("APPROVED", "COMMITTED"):
            if not idempotent:
                reason = (
                    f"Work order '{wo.id}' has status '{wo.status}' and cannot be approved (must be DRAFT)."
                )
                _record_rejection(
                    norm_wo,
                    event_type="DUPLICATE_APPROVAL_REJECTED",
                    reason=reason,
                    auth_mode=norm_mode,
                    actor=effective_actor,
                    session_id=session_id,
                )
                raise ValueError(reason)
            existing_res = db.scalars(
                select(PartReservation).where(PartReservation.work_order_id == wo.id)
            ).all()
            return {
                "wo_id": wo.id,
                "work_order_id": wo.id,
                "status": "COMMITTED",
                "work_order_status": wo.status,
                "auth_mode": norm_mode,
                "approved_by": wo.approved_by,
                "approved_at": wo.approved_at.isoformat() if wo.approved_at else None,
                "reservation_ids": [r.id for r in existing_res],
                "reservations": [
                    {
                        "reservation_id": r.id,
                        "work_order_id": r.work_order_id,
                        "part_number": r.part_number,
                        "quantity": r.quantity,
                        "status": r.status,
                    }
                    for r in existing_res
                ],
                "idempotent_replay": True,
            }

        if wo.status != "DRAFT":
            reason = f"Work order '{wo.id}' has status '{wo.status}' and cannot be committed (must be DRAFT)."
            _record_rejection(
                norm_wo,
                event_type="CONFIRMATION_FAILED",
                reason=reason,
                auth_mode=norm_mode,
                actor=effective_actor,
                session_id=session_id,
            )
            raise ValueError(reason)

        # Validate token & spoken phrase
        token_rec: ConfirmationToken | None = None
        if norm_mode == "SPOKEN_TOKEN":
            try:
                token_rec = _validate_token(db, norm_wo, token, now=now)
            except ValueError as exc:
                _record_rejection(
                    norm_wo,
                    event_type="CONFIRMATION_FAILED",
                    reason=str(exc),
                    auth_mode=norm_mode,
                    actor=effective_actor,
                    session_id=session_id,
                )
                raise

            expected = _normalize_phrase(token_rec.expected_phrase)
            actual = _normalize_phrase(spoken_phrase or "")
            if actual != expected:
                reason = (
                    f"Ambiguous or mismatched spoken confirmation phrase. "
                    f"Expected exact phrase '{token_rec.expected_phrase}'; work order remains DRAFT."
                )
                _record_rejection(
                    norm_wo,
                    event_type="CONFIRMATION_AMBIGUOUS",
                    reason=reason,
                    auth_mode=norm_mode,
                    actor=effective_actor,
                    session_id=session_id,
                )
                raise ValueError(reason)
        elif norm_mode == "UI_APPROVAL":
            if require_token_for_ui or (token is not None and token.strip() != ""):
                try:
                    token_rec = _validate_token(db, norm_wo, token, now=now)
                except ValueError as exc:
                    _record_rejection(
                        norm_wo,
                        event_type="CONFIRMATION_FAILED",
                        reason=str(exc),
                        auth_mode=norm_mode,
                        actor=effective_actor,
                        session_id=session_id,
                    )
                    raise

        # Optional backend LOTO prerequisite gate (workflow acknowledgement, not physical lockout proof)
        linked_session: IncidentSession | None = (
            db.get(IncidentSession, session_id) if session_id else None
        )
        if require_loto_ack:
            if linked_session is None or not linked_session.loto_acknowledged:
                reason = (
                    f"LOTO prerequisite ({wo.loto_procedure_id}) has not been acknowledged "
                    f"for session '{session_id}'. Acknowledge LOTO prerequisite before commit."
                )
                _record_rejection(
                    norm_wo,
                    event_type="CONFIRMATION_FAILED",
                    reason=reason,
                    auth_mode=norm_mode,
                    actor=effective_actor,
                    session_id=session_id,
                )
                raise ValueError(reason)

        # Atomic PostgreSQL transaction: reserve all parts + commit work order + mark token used + audit
        created_reservations: list[dict[str, Any]] = []
        reservation_ids: list[int] = []

        for item in wo.parts_requested:
            part_num = str(item["part_number"]).strip().upper()
            qty = int(item.get("quantity", 1))
            if qty <= 0:
                raise ValueError(f"Invalid requested quantity {qty} for part {part_num}.")

            part = db.get(InventoryPart, part_num)
            if part is None:
                raise LookupError(f"Requested part '{part_num}' not found in inventory.")

            available = part.quantity_in_stock - part.quantity_reserved
            if available < qty:
                raise ValueError(
                    f"Insufficient available stock for {part_num}: requested {qty}, available {available}."
                )

            part.quantity_reserved += qty
            reservation = PartReservation(
                work_order_id=wo.id,
                part_number=part.part_number,
                quantity=qty,
                status="RESERVED",
                reserved_at=now,
                reserved_by=effective_actor,
            )
            db.add(reservation)
            db.flush()
            reservation_ids.append(reservation.id)
            created_reservations.append(
                {
                    "reservation_id": reservation.id,
                    "work_order_id": wo.id,
                    "part_number": part.part_number,
                    "quantity": qty,
                    "status": reservation.status,
                    "warehouse_location": part.warehouse_location,
                    "remaining_available": part.quantity_in_stock - part.quantity_reserved,
                }
            )
            record_audit_event(
                db,
                "PART_RESERVED",
                session_id=session_id,
                work_order_id=wo.id,
                actor=effective_actor,
                auth_mode=norm_mode,
                outcome="SUCCESS",
                details={
                    "reservation_id": reservation.id,
                    "part_number": part.part_number,
                    "quantity": qty,
                },
            )

        wo.status = "APPROVED"
        wo.approved_at = now
        wo.approved_by = effective_actor

        if token_rec is not None:
            token_rec.status = "USED"
            token_rec.used_at = now
        else:
            # Mark any active tokens for this draft as USED/REVOKED on explicit UI approval
            active_tokens = db.scalars(
                select(ConfirmationToken).where(
                    ConfirmationToken.draft_wo_id == wo.id,
                    ConfirmationToken.status == "ACTIVE",
                )
            ).all()
            for tok in active_tokens:
                tok.status = "USED"
                tok.used_at = now

        if linked_session is not None and linked_session.state == WorkflowState.CONFIRMATION_GATE.value:
            transition_session_state(
                db,
                linked_session,
                WorkflowState.CMMS_COMMITTED,
                actor=effective_actor,
                details={"work_order_id": wo.id, "auth_mode": norm_mode},
            )

        record_audit_event(
            db,
            "WORK_ORDER_COMMITTED",
            session_id=session_id,
            work_order_id=wo.id,
            actor=effective_actor,
            auth_mode=norm_mode,
            outcome="SUCCESS",
            details={
                "reservation_ids": reservation_ids,
                "parts_count": len(reservation_ids),
            },
        )

        db.commit()
        db.refresh(wo)

        return {
            "wo_id": wo.id,
            "work_order_id": wo.id,
            "status": "COMMITTED",
            "work_order_status": wo.status,
            "auth_mode": norm_mode,
            "approved_by": wo.approved_by,
            "approved_at": wo.approved_at.isoformat() if wo.approved_at else None,
            "reservation_ids": reservation_ids,
            "reservations": created_reservations,
            "idempotent_replay": False,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        if owns_session:
            db.close()


def approve_work_order(
    work_order_id: str,
    approved_by: str,
    session: Session | None = None,
    *,
    token: str | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:
    """Explicit UI approval entry point (preserves M2/M6 contract, routed through shared commit service)."""
    result = commit_work_order_and_reserve(
        draft_wo_id=work_order_id,
        auth_mode="UI_APPROVAL",
        token=token,
        approved_by=approved_by,
        session_id=session_id,
        require_token_for_ui=False,
        idempotent=False,
        session=session,
    )
    return {
        "work_order_id": result["work_order_id"],
        "status": result["work_order_status"],
        "approved_by": result["approved_by"],
        "approved_at": result["approved_at"],
        "reservations": result["reservations"],
        "reservation_ids": result["reservation_ids"],
    }
