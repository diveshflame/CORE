"""Phase 4 verification tests: D4 (incident_started_at), D6 (source detail API), D19 (select-option DRAFT-only)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.main import app
from backend.db.models import AuditEvent, ConfirmationToken, PartReservation, WorkOrder
from backend.db.session import SessionLocal


def test_d6_source_detail_endpoint_returns_real_passages() -> None:
    with TestClient(app) as client:
        r_inc = client.get("/api/sources/INC-8821")
        assert r_inc.status_code == 200
        inc_data = r_inc.json()
        assert inc_data["source_id"] == "INC-8821"
        assert "8821" in inc_data["title"]
        assert "SKF-7014" in inc_data["passage"]

        r_inv = client.get("/api/sources/INV-SKF-7014")
        assert r_inv.status_code == 200
        inv_data = r_inv.json()
        assert "SKF-7014" in inv_data["title"]
        assert "Warehouse Bay 14-B" in inv_data["passage"]

        r_alt = client.get("/api/sources/ENG-ALT-2025-14")
        assert r_alt.status_code == 200
        alt_data = r_alt.json()
        assert "NSK-7014-HV" in alt_data["passage"]

        r_loto = client.get("/api/sources/LOTO-E-12")
        assert r_loto.status_code == 200
        loto_data = r_loto.json()
        assert "LOTO" in loto_data["passage"]

        r_missing = client.get("/api/sources/UNKNOWN-SOURCE-9999")
        assert r_missing.status_code == 404


def test_d19_select_option_creates_draft_work_order_without_reserving_parts() -> None:
    created_wo_id: str | None = None
    with SessionLocal() as db:
        wo9042_existed_before = db.get(WorkOrder, "WO-9042") is not None
    try:
        with TestClient(app) as client:
            resp = client.post(
                "/api/incidents/K-402/select-option",
                json={
                    "option_name": "Option B: Full spindle frame dismount & bench rebuild",
                    "summary": "Complete spindle teardown on maintenance bench.",
                    "estimated_recovery_min": 240,
                    "alarm_code": "E-914",
                    "loto_procedure_id": "E-12",
                    "parts_requested": [{"part_number": "SKF-7014", "quantity": 1}],
                    "execution_steps": [
                        {"step": 1, "instruction": "Zero-energy verification (LOTO #E-12)", "completed": False},
                        {"step": 2, "instruction": "Dismount spindle frame for bench rebuild", "completed": False},
                    ],
                    "sources": ["INC-8821", "MAN-K402-E914", "LOTO-E-12"],
                },
            )
            assert resp.status_code == 200, resp.text
            data = resp.json()
            created_wo_id = data["work_order_id"]
            assert data["status"] == "DRAFT"
            assert data["work_order"]["status"] == "DRAFT"
            assert data["work_order"]["approved_at"] is None
            assert data["work_order"]["approved_by"] is None
            assert data["work_order"]["estimated_recovery_min"] == 240
            assert data["work_order"]["recommended_option"].startswith("Option B")

        with SessionLocal() as db:
            reservations = db.scalars(
                select(PartReservation).where(PartReservation.work_order_id == created_wo_id)
            ).all()
            assert reservations == []
    finally:
        if created_wo_id and (created_wo_id != "WO-9042" or not wo9042_existed_before):
            with SessionLocal() as db:
                db.query(ConfirmationToken).filter(ConfirmationToken.draft_wo_id == created_wo_id).delete()
                db.query(AuditEvent).filter(AuditEvent.work_order_id == created_wo_id).delete()
                db.query(PartReservation).filter(PartReservation.work_order_id == created_wo_id).delete()
                db.query(WorkOrder).filter(WorkOrder.id == created_wo_id).delete()
                db.commit()


def test_d4_machine_context_includes_incident_started_at_field() -> None:
    with TestClient(app) as client:
        resp = client.get("/api/machines/K-402")
        assert resp.status_code == 200
        body = resp.json()
        assert "incident_started_at" in body
        assert body["machine"]["id"] == "K-402"
