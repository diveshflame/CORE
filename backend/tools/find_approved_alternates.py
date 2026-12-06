"""Agent tool: find organization-approved compatible replacement parts."""

from __future__ import annotations

from typing import Any

from backend.db.session import SessionLocal
from backend.db.storage import PostgresFactoryStore


def find_approved_alternates(part_number: str) -> dict[str, Any]:
    """Find engineering-approved replacement parts and their current stock levels.

    Args:
        part_number: Primary spare part number (e.g. "SKF-7014-HV" or "INV-600A").

    Returns:
        Dictionary listing only approved alternates with stock, compatibility notes, and approval_ref sources.
    """
    norm_part = part_number.strip().upper()
    with SessionLocal() as session:
        store = PostgresFactoryStore(session)
        alternates = store.list_approved_alternates(norm_part)
        results: list[dict[str, Any]] = []
        sources: list[str] = []

        for alt in alternates:
            alt_part = store.get_part(alt.alternate_part_number)
            in_stock_qty = alt_part.quantity_in_stock if alt_part else 0
            reserved_qty = alt_part.quantity_reserved if alt_part else 0
            available = max(0, in_stock_qty - reserved_qty)
            sources.append(alt.approval_ref)
            if alt_part is not None:
                sources.append(f"INV-{alt_part.part_number}")
            results.append(
                {
                    "primary_part_number": alt.primary_part_number,
                    "alternate_part_number": alt.alternate_part_number,
                    "alternate_name": alt_part.name if alt_part else alt.alternate_part_number,
                    "quantity_in_stock": in_stock_qty,
                    "quantity_reserved": reserved_qty,
                    "available_quantity": available,
                    "in_stock": available > 0,
                    "warehouse_location": alt_part.warehouse_location if alt_part else None,
                    "unit_cost_usd": alt_part.unit_cost_usd if alt_part else None,
                    "compatibility_notes": alt.compatibility_notes,
                    "approval_ref": alt.approval_ref,
                    "approved_by": alt.approved_by,
                    "recovery_time_delta_min": alt.recovery_time_delta_min,
                    "source_id": alt.approval_ref,
                }
            )

    return {
        "primary_part_number": norm_part,
        "count": len(results),
        "alternates": results,
        "sources": list(dict.fromkeys(sources)),
    }
