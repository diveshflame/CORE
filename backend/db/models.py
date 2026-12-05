"""SQLAlchemy ORM models for C.O.R.E. simulated factory data."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for all C.O.R.E. database models."""


class Machine(Base):
    __tablename__ = "machines"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    machine_type: Mapped[str] = mapped_column(String(128), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    location: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="RUNNING")
    downtime_cost_per_min: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    loto_procedure_id: Mapped[str] = mapped_column(String(32), nullable=False)
    spindle_specs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    alarms: Mapped[list[Alarm]] = relationship(back_populates="machine", cascade="all, delete-orphan")
    incidents: Mapped[list[MaintenanceIncident]] = relationship(back_populates="machine")
    work_orders: Mapped[list[WorkOrder]] = relationship(back_populates="machine")


class Alarm(Base):
    __tablename__ = "alarms"
    __table_args__ = (UniqueConstraint("machine_id", "alarm_code", name="uq_alarms_machine_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alarm_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="P2")
    loto_procedure_id: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sensor_readings: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    machine: Mapped[Machine] = relationship(back_populates="alarms")


class MaintenanceIncident(Base):
    __tablename__ = "maintenance_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_number: Mapped[int] = mapped_column(Integer, nullable=False, unique=True, index=True)
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.id"), nullable=False, index=True)
    alarm_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    symptoms: Mapped[str] = mapped_column(Text, nullable=False)
    root_cause: Mapped[str] = mapped_column(Text, nullable=False)
    resolution: Mapped[str] = mapped_column(Text, nullable=False)
    parts_used: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    loto_procedure_id: Mapped[str] = mapped_column(String(32), nullable=False)
    recovery_time_min: Mapped[int] = mapped_column(Integer, nullable=False)
    technician: Mapped[str] = mapped_column(String(128), nullable=False)
    sensor_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    machine: Mapped[Machine] = relationship(back_populates="incidents")


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    contact_email: Mapped[str] = mapped_column(String(128), nullable=False)
    standard_lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False)
    expedited_lead_time_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    expedited_shipping_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    reliability_rating: Mapped[float] = mapped_column(Float, nullable=False, default=4.5)

    parts: Mapped[list[InventoryPart]] = relationship(back_populates="supplier")


class InventoryPart(Base):
    __tablename__ = "inventory"

    part_number: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    quantity_in_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quantity_reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    warehouse_location: Mapped[str] = mapped_column(String(64), nullable=False)
    unit_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.id"), nullable=False, index=True)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    specs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    supplier: Mapped[Supplier] = relationship(back_populates="parts")
    alternates: Mapped[list[ApprovedAlternate]] = relationship(
        foreign_keys="ApprovedAlternate.primary_part_number",
        back_populates="primary_part",
        cascade="all, delete-orphan",
    )


class ApprovedAlternate(Base):
    __tablename__ = "approved_alternates"
    __table_args__ = (
        UniqueConstraint("primary_part_number", "alternate_part_number", name="uq_approved_alternates_pair"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    primary_part_number: Mapped[str] = mapped_column(
        ForeignKey("inventory.part_number"), nullable=False, index=True
    )
    alternate_part_number: Mapped[str] = mapped_column(
        ForeignKey("inventory.part_number"), nullable=False, index=True
    )
    compatibility_notes: Mapped[str] = mapped_column(Text, nullable=False)
    approval_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    approved_by: Mapped[str] = mapped_column(String(128), nullable=False)
    is_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    recovery_time_delta_min: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    primary_part: Mapped[InventoryPart] = relationship(
        foreign_keys=[primary_part_number], back_populates="alternates"
    )
    alternate_part: Mapped[InventoryPart] = relationship(foreign_keys=[alternate_part_number])


class WorkOrder(Base):
    __tablename__ = "work_orders"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.id"), nullable=False, index=True)
    alarm_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="P1")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    assignee: Mapped[str | None] = mapped_column(String(128), nullable=True)
    recommended_option: Mapped[str] = mapped_column(Text, nullable=False)
    estimated_recovery_min: Mapped[int] = mapped_column(Integer, nullable=False)
    loto_procedure_id: Mapped[str] = mapped_column(String(32), nullable=False)
    parts_requested: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    execution_steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    sources: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    machine: Mapped[Machine] = relationship(back_populates="work_orders")
    reservations: Mapped[list[PartReservation]] = relationship(
        back_populates="work_order", cascade="all, delete-orphan"
    )


class PartReservation(Base):
    __tablename__ = "part_reservations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    work_order_id: Mapped[str] = mapped_column(ForeignKey("work_orders.id"), nullable=False, index=True)
    part_number: Mapped[str] = mapped_column(ForeignKey("inventory.part_number"), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="RESERVED")
    reserved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    reserved_by: Mapped[str] = mapped_column(String(128), nullable=False)

    work_order: Mapped[WorkOrder] = relationship(back_populates="reservations")
    part: Mapped[InventoryPart] = relationship()


class IncidentSession(Base):
    """Persistent PostgreSQL checkpoint for the stateful recovery workflow."""

    __tablename__ = "incident_sessions"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    asset_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    alarm_code: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="IDLE", index=True)
    draft_wo_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    loto_acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    messages: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    sources: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    tool_calls: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class ConfirmationToken(Base):
    """One-time cryptographic confirmation token verifier for a staged DRAFT work order.

    Only the SHA-256 hex digest is persisted; raw tokens are never stored or logged.
    """

    __tablename__ = "confirmation_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    draft_wo_id: Mapped[str] = mapped_column(
        ForeignKey("work_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expected_phrase: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE", index=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditEvent(Base):
    """Persistent audit log for workflow transitions, drafts, confirmations, commits, and reservations."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    work_order_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    actor: Mapped[str | None] = mapped_column(String(128), nullable=True)
    auth_mode: Mapped[str | None] = mapped_column(String(32), nullable=True)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False, default="SUCCESS")
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
