"""Small storage interface so local PostgreSQL can be swapped for Cloud SQL or other stores."""

from __future__ import annotations

from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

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


class FactoryStore(Protocol):
    """Minimal storage interface for factory operational records."""

    def get_machine(self, machine_id: str) -> Machine | None: ...

    def get_alarm(self, machine_id: str, alarm_code: str) -> Alarm | None: ...

    def list_maintenance_history(
        self, machine_id: str | None = None, alarm_code: str | None = None
    ) -> list[MaintenanceIncident]: ...

    def get_part(self, part_number: str) -> InventoryPart | None: ...

    def list_approved_alternates(self, primary_part_number: str) -> list[ApprovedAlternate]: ...

    def get_supplier(self, supplier_id: str) -> Supplier | None: ...

    def get_work_order(self, work_order_id: str) -> WorkOrder | None: ...

    def list_work_orders(self, status: str | None = None) -> list[WorkOrder]: ...

    def list_reservations(self, work_order_id: str | None = None) -> list[PartReservation]: ...


class PostgresFactoryStore:
    """SQLAlchemy-backed PostgreSQL implementation of FactoryStore."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_machine(self, machine_id: str) -> Machine | None:
        return self._session.get(Machine, machine_id)

    def get_alarm(self, machine_id: str, alarm_code: str) -> Alarm | None:
        stmt = select(Alarm).where(
            Alarm.machine_id == machine_id,
            Alarm.alarm_code == alarm_code,
        )
        return self._session.scalar(stmt)

    def list_maintenance_history(
        self, machine_id: str | None = None, alarm_code: str | None = None
    ) -> list[MaintenanceIncident]:
        stmt = select(MaintenanceIncident).order_by(MaintenanceIncident.occurred_at.desc())
        if machine_id is not None:
            stmt = stmt.where(MaintenanceIncident.machine_id == machine_id)
        if alarm_code is not None:
            stmt = stmt.where(MaintenanceIncident.alarm_code == alarm_code)
        return list(self._session.scalars(stmt).all())

    def get_part(self, part_number: str) -> InventoryPart | None:
        return self._session.get(InventoryPart, part_number)

    def list_approved_alternates(self, primary_part_number: str) -> list[ApprovedAlternate]:
        stmt = select(ApprovedAlternate).where(
            ApprovedAlternate.primary_part_number == primary_part_number,
            ApprovedAlternate.is_approved.is_(True),
        )
        return list(self._session.scalars(stmt).all())

    def get_supplier(self, supplier_id: str) -> Supplier | None:
        return self._session.get(Supplier, supplier_id)

    def get_work_order(self, work_order_id: str) -> WorkOrder | None:
        return self._session.get(WorkOrder, work_order_id)

    def list_work_orders(self, status: str | None = None) -> list[WorkOrder]:
        stmt = select(WorkOrder).order_by(WorkOrder.created_at.desc())
        if status is not None:
            stmt = stmt.where(WorkOrder.status == status)
        return list(self._session.scalars(stmt).all())

    def list_reservations(self, work_order_id: str | None = None) -> list[PartReservation]:
        stmt = select(PartReservation)
        if work_order_id is not None:
            stmt = stmt.where(PartReservation.work_order_id == work_order_id)
        return list(self._session.scalars(stmt).all())
