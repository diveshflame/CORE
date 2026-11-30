"""Idempotent database seed script for C.O.R.E. simulated factory data.

Run from repository root:
    python -m backend.db.seed
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import (
    Alarm,
    ApprovedAlternate,
    InventoryPart,
    Machine,
    MaintenanceIncident,
    Supplier,
    WorkOrder,
)
from backend.db.session import SessionLocal, init_db

SEED_DIR = Path(__file__).resolve().parents[2] / "data" / "seed"


def _load_json(filename: str) -> list[dict[str, Any]]:
    path = SEED_DIR / filename
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _parse_dt(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _upsert_machines(session: Session, rows: list[dict[str, Any]]) -> int:
    for row in rows:
        existing = session.get(Machine, row["id"])
        if existing is None:
            session.add(Machine(**row))
        else:
            for key, value in row.items():
                setattr(existing, key, value)
    return len(rows)


def _upsert_alarms(session: Session, rows: list[dict[str, Any]]) -> int:
    for row in rows:
        existing = session.scalar(
            select(Alarm).where(
                Alarm.machine_id == row["machine_id"],
                Alarm.alarm_code == row["alarm_code"],
            )
        )
        if existing is None:
            session.add(Alarm(**row))
        else:
            for key, value in row.items():
                setattr(existing, key, value)
    return len(rows)


def _upsert_suppliers(session: Session, rows: list[dict[str, Any]]) -> int:
    for row in rows:
        existing = session.get(Supplier, row["id"])
        if existing is None:
            session.add(Supplier(**row))
        else:
            for key, value in row.items():
                setattr(existing, key, value)
    return len(rows)


def _upsert_inventory(session: Session, rows: list[dict[str, Any]]) -> int:
    for row in rows:
        existing = session.get(InventoryPart, row["part_number"])
        if existing is None:
            session.add(InventoryPart(**row))
        else:
            for key, value in row.items():
                setattr(existing, key, value)
    return len(rows)


def _upsert_alternates(session: Session, rows: list[dict[str, Any]]) -> int:
    for row in rows:
        existing = session.scalar(
            select(ApprovedAlternate).where(
                ApprovedAlternate.primary_part_number == row["primary_part_number"],
                ApprovedAlternate.alternate_part_number == row["alternate_part_number"],
            )
        )
        if existing is None:
            session.add(ApprovedAlternate(**row))
        else:
            for key, value in row.items():
                setattr(existing, key, value)
    return len(rows)


def _upsert_maintenance_history(session: Session, rows: list[dict[str, Any]]) -> int:
    for row in rows:
        payload = {**row, "occurred_at": _parse_dt(row["occurred_at"])}
        existing = session.scalar(
            select(MaintenanceIncident).where(
                MaintenanceIncident.incident_number == row["incident_number"]
            )
        )
        if existing is None:
            session.add(MaintenanceIncident(**payload))
        else:
            for key, value in payload.items():
                setattr(existing, key, value)
    return len(rows)


def _upsert_work_orders(session: Session, rows: list[dict[str, Any]]) -> int:
    for row in rows:
        payload = {
            **row,
            "created_at": _parse_dt(row["created_at"]),
            "approved_at": _parse_dt(row.get("approved_at")),
        }
        existing = session.get(WorkOrder, row["id"])
        if existing is None:
            session.add(WorkOrder(**payload))
        else:
            for key, value in payload.items():
                setattr(existing, key, value)
    return len(rows)


def seed_all(session: Session) -> dict[str, int]:
    """Load and upsert all seed datasets into the database."""
    counts: dict[str, int] = {}
    counts["machines"] = _upsert_machines(session, _load_json("machines.json"))
    session.flush()
    counts["alarms"] = _upsert_alarms(session, _load_json("alarms.json"))
    counts["suppliers"] = _upsert_suppliers(session, _load_json("suppliers.json"))
    session.flush()
    counts["inventory"] = _upsert_inventory(session, _load_json("inventory.json"))
    session.flush()
    counts["approved_alternates"] = _upsert_alternates(
        session, _load_json("approved_alternates.json")
    )
    counts["maintenance_history"] = _upsert_maintenance_history(
        session, _load_json("maintenance_history.json")
    )
    counts["work_orders"] = _upsert_work_orders(session, _load_json("work_orders.json"))
    session.commit()
    return counts


def main() -> None:
    init_db()
    with SessionLocal() as session:
        counts = seed_all(session)
    summary = ", ".join(f"{table}={count}" for table, count in counts.items())
    print(f"Seeded C.O.R.E. database successfully: {summary}")


if __name__ == "__main__":
    main()
