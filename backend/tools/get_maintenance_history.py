"""Agent tool: look up past maintenance incidents and current machine/alarm context."""

from __future__ import annotations

from typing import Any

from backend.db.session import SessionLocal
from backend.db.storage import PostgresFactoryStore


def get_maintenance_history(
    machine_id: str | None = None,
    alarm_code: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Retrieve historical maintenance incidents, machine specs, and alarm telemetry.

    Args:
        machine_id: Machine asset tag such as "K-402" (optional).
        alarm_code: Machine alarm code such as "E-914" (optional).
        limit: Maximum number of past incidents to return.

    Returns:
        Dictionary with machine details, alarm readings (if matched), and past incidents with source IDs.
    """
    norm_machine = machine_id.strip().upper() if machine_id else None
    norm_alarm = alarm_code.strip().upper() if alarm_code else None
    max_items = max(1, min(int(limit), 50))

    with SessionLocal() as session:
        store = PostgresFactoryStore(session)
        machine = store.get_machine(norm_machine) if norm_machine else None
        alarm = store.get_alarm(norm_machine, norm_alarm) if (norm_machine and norm_alarm) else None
        if alarm is None and norm_machine and not norm_alarm:
            from sqlalchemy import select
            from backend.db.models import Alarm

            alarm = session.scalar(
                select(Alarm).where(Alarm.machine_id == norm_machine, Alarm.is_active.is_(True))
            )
        incidents = store.list_maintenance_history(machine_id=norm_machine, alarm_code=norm_alarm)[:max_items]

    incident_dicts: list[dict[str, Any]] = []
    sources: list[str] = []
    for inc in incidents:
        source_id = f"INC-{inc.incident_number}"
        sources.append(source_id)
        incident_dicts.append(
            {
                "source_id": source_id,
                "incident_number": inc.incident_number,
                "machine_id": inc.machine_id,
                "alarm_code": inc.alarm_code,
                "occurred_at": inc.occurred_at.isoformat(),
                "symptoms": inc.symptoms,
                "root_cause": inc.root_cause,
                "resolution": inc.resolution,
                "parts_used": inc.parts_used,
                "loto_procedure_id": inc.loto_procedure_id,
                "recovery_time_min": inc.recovery_time_min,
                "technician": inc.technician,
                "sensor_snapshot": inc.sensor_snapshot,
            }
        )

    machine_dict = None
    if machine is not None:
        machine_dict = {
            "id": machine.id,
            "name": machine.name,
            "machine_type": machine.machine_type,
            "model": machine.model,
            "location": machine.location,
            "status": machine.status,
            "downtime_cost_per_min": machine.downtime_cost_per_min,
            "loto_procedure_id": machine.loto_procedure_id,
            "spindle_specs": machine.spindle_specs,
        }

    alarm_dict = None
    if alarm is not None:
        alarm_dict = {
            "alarm_code": alarm.alarm_code,
            "machine_id": alarm.machine_id,
            "title": alarm.title,
            "description": alarm.description,
            "severity": alarm.severity,
            "loto_procedure_id": alarm.loto_procedure_id,
            "is_active": alarm.is_active,
            "sensor_readings": alarm.sensor_readings,
        }

    return {
        "machine_found": machine is not None if norm_machine else None,
        "machine": machine_dict,
        "alarm": alarm_dict,
        "count": len(incident_dicts),
        "incidents": incident_dicts,
        "sources": sources,
    }
