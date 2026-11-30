"""Agent tool: check real-time spare-part inventory and warehouse location."""

from __future__ import annotations

from typing import Any

from backend.db.session import SessionLocal
from backend.db.storage import PostgresFactoryStore


def check_inventory(part_number: str) -> dict[str, Any]:
    """Check stock level, reservations, and warehouse location for a spare part.

    Args:
        part_number: Spare part identifier such as "SKF-7014" or "SR-402".

    Returns:
        Dictionary with availability counts, warehouse location, unit cost, and source_id.
    """
    norm_part = part_number.strip().upper()
    with SessionLocal() as session:
        store = PostgresFactoryStore(session)
        part = store.get_part(norm_part)

    if part is None:
        return {
            "found": False,
            "part_number": norm_part,
            "in_stock": False,
            "quantity_in_stock": 0,
            "quantity_reserved": 0,
            "available_quantity": 0,
            "message": f"Part {norm_part} was not found in plant inventory.",
            "sources": [],
        }

    available = max(0, part.quantity_in_stock - part.quantity_reserved)
    source_id = f"INV-{part.part_number}"
    return {
        "found": True,
        "source_id": source_id,
        "part_number": part.part_number,
        "name": part.name,
        "category": part.category,
        "description": part.description,
        "quantity_in_stock": part.quantity_in_stock,
        "quantity_reserved": part.quantity_reserved,
        "available_quantity": available,
        "in_stock": available > 0,
        "warehouse_location": part.warehouse_location,
        "unit_cost_usd": part.unit_cost_usd,
        "supplier_id": part.supplier_id,
        "lead_time_days": part.lead_time_days,
        "specs": part.specs,
        "sources": [source_id],
    }
