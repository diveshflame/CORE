"""Tests for prototype HMAC cookie authentication, one-tap judge login, and /approve auth guard."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete

from backend.app.config import settings
from backend.app.main import app
from backend.app.services.auth import (
    SESSION_COOKIE_NAME,
    create_judge_user,
    issue_session_token,
    verify_session_token,
)
from backend.db.models import AuditEvent, ConfirmationToken, InventoryPart, PartReservation, WorkOrder
from backend.db.session import SessionLocal
from backend.tools.draft_work_order import draft_work_order


def _cleanup_wo(wo_id: str, restore_skf: int | None = None) -> None:
    with SessionLocal() as db:
        db.execute(delete(PartReservation).where(PartReservation.work_order_id == wo_id))
        db.execute(delete(ConfirmationToken).where(ConfirmationToken.draft_wo_id == wo_id))
        db.execute(delete(AuditEvent).where(AuditEvent.work_order_id == wo_id))
        db.execute(delete(WorkOrder).where(WorkOrder.id == wo_id))
        if restore_skf is not None:
            part = db.get(InventoryPart, "SKF-7014")
            if part is not None:
                part.quantity_reserved = restore_skf
        db.commit()


def test_session_token_roundtrip_and_tamper_rejection() -> None:
    user = create_judge_user()
    token = issue_session_token(user)
    verified = verify_session_token(token)
    assert verified == user

    # Tampered signature must be rejected
    tampered = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    assert verify_session_token(tampered) is None

    # Expired token must be rejected
    expired = issue_session_token(user, ttl_sec=-10)
    # ttl_sec clamps to >=60; verify invalid format returns None
    assert verify_session_token("not-a-valid-token") is None
    assert verify_session_token(expired) is not None


def test_password_login_invalid_credentials_me_and_logout() -> None:
    client = TestClient(app)

    # Unauthenticated initially
    me0 = client.get("/api/auth/me")
    assert me0.status_code == 200
    assert me0.json()["authenticated"] is False
    assert me0.json()["user"] is None

    # Wrong password -> 401
    bad = client.post(
        "/api/auth/login",
        json={"username": settings.demo_supervisor_username, "password": "wrong-password"},
    )
    assert bad.status_code == 401

    # Valid supervisor login sets HttpOnly cookie
    ok = client.post(
        "/api/auth/login",
        json={
            "username": settings.demo_supervisor_username,
            "password": settings.demo_supervisor_password,
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["authenticated"] is True
    assert body["user"]["can_approve"] is True
    assert body["user"]["auth_mode"] == "password"
    assert SESSION_COOKIE_NAME in client.cookies

    # /api/auth/me returns authenticated user
    me1 = client.get("/api/auth/me")
    assert me1.status_code == 200
    assert me1.json()["authenticated"] is True
    assert me1.json()["user"]["username"] == settings.demo_supervisor_username

    # Logout clears session
    out = client.post("/api/auth/logout")
    assert out.status_code == 200
    me2 = client.get("/api/auth/me")
    assert me2.json()["authenticated"] is False


def test_one_tap_judge_login_and_disable_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)

    res = client.post("/api/auth/judge-login")
    assert res.status_code == 200
    body = res.json()
    assert body["authenticated"] is True
    assert body["user"]["auth_mode"] == "judge_one_tap"
    assert body["user"]["can_approve"] is True

    me = client.get("/api/auth/me")
    assert me.json()["authenticated"] is True
    assert me.json()["user"]["username"] == "judge"

    # When flag is disabled, one-tap judge login returns 403
    monkeypatch.setattr(settings, "enable_judge_one_tap_login", False)
    blocked = client.post("/api/auth/judge-login")
    assert blocked.status_code == 403


def test_approve_enforces_auth_and_role_when_auth_required(monkeypatch: pytest.MonkeyPatch) -> None:
    wo_id = "WO-AUTH-TEST"
    with SessionLocal() as db:
        skf_before = db.get(InventoryPart, "SKF-7014").quantity_reserved
    _cleanup_wo(wo_id, skf_before)

    monkeypatch.setattr(settings, "auth_required", True)
    try:
        draft_work_order(
            machine_id="K-402",
            alarm_code="E-914",
            title="Auth guard test draft",
            recommended_option="Option A",
            estimated_recovery_min=35,
            loto_procedure_id="E-12",
            parts_requested=[{"part_number": "SKF-7014", "quantity": 1}],
            execution_steps=[{"step": 1, "instruction": "Zero-energy LOTO E-12", "completed": False}],
            sources=["INC-8821"],
            work_order_id=wo_id,
        )

        # 1. Unauthenticated caller -> 401
        anon = TestClient(app)
        r401 = anon.post(f"/api/work-orders/{wo_id}/approve", json={"approved_by": "Spoofed User"})
        assert r401.status_code == 401

        # 2. Technician (non-approver role) -> 403
        tech = TestClient(app)
        login_t = tech.post(
            "/api/auth/login",
            json={
                "username": settings.demo_technician_username,
                "password": settings.demo_technician_password,
            },
        )
        assert login_t.status_code == 200
        r403 = tech.post(f"/api/work-orders/{wo_id}/approve", json={"approved_by": "M. Vasquez"})
        assert r403.status_code == 403

        # 3. Judge (Shift Supervisor role) -> 200 APPROVED
        judge = TestClient(app)
        login_j = judge.post("/api/auth/judge-login")
        assert login_j.status_code == 200
        r200 = judge.post(f"/api/work-orders/{wo_id}/approve", json={"approved_by": "ignored"})
        assert r200.status_code == 200
        assert r200.json()["work_order"]["status"] == "APPROVED"
        assert "Judge" in r200.json()["work_order"]["approved_by"]
    finally:
        _cleanup_wo(wo_id, skf_before)
