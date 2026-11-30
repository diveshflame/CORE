"""Tests verifying M1 database schema and seeded factory data."""

from __future__ import annotations

from sqlalchemy import select

from backend.db.models import (
    Alarm,
    ApprovedAlternate,
    InventoryPart,
    Machine,
    MaintenanceIncident,
    PartReservation,
    Supplier,
    WorkOrder,
)
from backend.db.session import SessionLocal
from backend.db.storage import PostgresFactoryStore


def test_k402_machine_and_e914_alarm_exist() -> None:
    with SessionLocal() as session:
        store = PostgresFactoryStore(session)

        machine = store.get_machine("K-402")
        assert machine is not None
        assert machine.name == "CNC K-402"
        assert machine.location == "Bay 08-B"
        assert machine.downtime_cost_per_min == 4200.0
        assert machine.loto_procedure_id == "E-12"

        alarm = store.get_alarm("K-402", "E-914")
        assert alarm is not None
        assert alarm.severity == "P1"
        assert alarm.loto_procedure_id == "E-12"
        assert alarm.sensor_readings["current_a"]["value"] == 84.2
        assert alarm.sensor_readings["current_a"]["limit"] == 48.0
        assert alarm.sensor_readings["rms_vibration_mms"]["value"] == 8.4
        assert alarm.sensor_readings["rms_vibration_mms"]["limit"] == 4.5
        assert alarm.sensor_readings["bearing_temp_c"]["value"] == 112.0
        assert alarm.sensor_readings["bearing_temp_c"]["nominal"] == 65.0


def test_incident_8821_links_to_e914_and_similar_incidents_exist() -> None:
    with SessionLocal() as session:
        incident = session.scalar(
            select(MaintenanceIncident).where(MaintenanceIncident.incident_number == 8821)
        )
        assert incident is not None
        assert incident.machine_id == "K-402"
        assert incident.alarm_code == "E-914"
        assert "SKF-7014" in incident.parts_used
        assert incident.loto_procedure_id == "E-12"
        assert incident.recovery_time_min == 35

        all_incidents = session.scalars(select(MaintenanceIncident)).all()
        assert len(all_incidents) >= 4


def test_skf_7014_and_sr_402_inventory() -> None:
    with SessionLocal() as session:
        store = PostgresFactoryStore(session)

        bearing = store.get_part("SKF-7014")
        assert bearing is not None
        assert bearing.quantity_in_stock == 3
        assert bearing.warehouse_location == "Warehouse Bay 14-B"

        seal = store.get_part("SR-402")
        assert seal is not None
        assert seal.quantity_in_stock == 12


def test_out_of_stock_part_has_approved_alternate_in_stock() -> None:
    with SessionLocal() as session:
        store = PostgresFactoryStore(session)

        oos_parts = session.scalars(
            select(InventoryPart).where(InventoryPart.quantity_in_stock == 0)
        ).all()
        assert len(oos_parts) >= 1

        matched_alternate = False
        for part in oos_parts:
            alternates = store.list_approved_alternates(part.part_number)
            for alt in alternates:
                alt_part = store.get_part(alt.alternate_part_number)
                if alt_part is not None and alt_part.quantity_in_stock > 0:
                    matched_alternate = True
                    break
            if matched_alternate:
                break

        assert matched_alternate, "Expected at least one out-of-stock part with an in-stock approved alternate"


def test_suppliers_work_orders_and_clean_reservations() -> None:
    with SessionLocal() as session:
        suppliers = session.scalars(select(Supplier)).all()
        assert len(suppliers) >= 3

        work_orders = session.scalars(select(WorkOrder)).all()
        assert len(work_orders) >= 1
        assert session.get(WorkOrder, "WO-9042") is None

        reservations = session.scalars(select(PartReservation)).all()
        assert reservations == []
