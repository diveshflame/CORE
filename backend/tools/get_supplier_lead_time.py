"""Agent tool: check supplier standard and expedited lead times for a spare part."""

from __future__ import annotations

from typing import Any

from backend.db.session import SessionLocal
from backend.db.storage import PostgresFactoryStore


def get_supplier_lead_time(part_number: str) -> dict[str, Any]:
    """Look up supplier standard and expedited procurement lead times for a spare part.

    Args:
        part_number: Spare part number (e.g. "SKF-7014-HV" or "SKF-7014").

    Returns:
        Dictionary with supplier details, standard lead time in days, expedited hours, and source_id.
    """
    norm_part = part_number.strip().upper()
    with SessionLocal() as session:
        store = PostgresFactoryStore(session)
        part = store.get_part(norm_part)
        supplier = store.get_supplier(part.supplier_id) if part is not None else None

    if part is None or supplier is None:
        return {
            "found": False,
            "part_number": norm_part,
            "message": f"No supplier record found for part {norm_part}.",
            "sources": [],
        }

    source_id = supplier.id
    return {
        "found": True,
        "source_id": source_id,
        "part_number": part.part_number,
        "supplier_id": supplier.id,
        "supplier_name": supplier.name,
        "contact_email": supplier.contact_email,
        "standard_lead_time_days": supplier.standard_lead_time_days,
        "expedited_lead_time_hours": supplier.expedited_lead_time_hours,
        "expedited_shipping_cost_usd": supplier.expedited_shipping_cost_usd,
        "reliability_rating": supplier.reliability_rating,
        "sources": [source_id],
    }
