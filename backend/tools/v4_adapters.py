"""v4 proposal external tool contract adapters wrapping the existing M2 tools.

Preserves existing M2 implementations and storage logic while exposing the exact
v4 input/output schemas:
- search_manuals_v4(machine_id, alarm_code, q) -> {sop_id, loto_ref, steps[], citation}
- get_cmms_history(asset_id, error_code) -> {incidents[], prior_fix, mttr_min}
- check_erp_inventory(part_no) -> {qty_in_stock, warehouse_bin, status}
- find_approved_alternates(part_no) -> {alt_part_no, cert_id, qty_in_stock}
- get_supplier_lead_time(part_no) -> {vendor, lead_time_hrs, expedite}
- create_draft_work_order(asset_id, priority, loto_id, parts[]) -> {draft_wo_id, status: "DRAFT", confirmation_token}

CRITICAL SAFETY BOUNDARY: commit_work_order_and_reserve is NOT defined or exported here.
"""

from __future__ import annotations

import re
from typing import Any

from backend.tools.check_inventory import check_inventory
from backend.tools.draft_work_order import draft_work_order
from backend.tools.find_approved_alternates import find_approved_alternates as _find_alternates
from backend.tools.get_maintenance_history import get_maintenance_history
from backend.tools.get_supplier_lead_time import get_supplier_lead_time as _get_supplier_lead_time
from backend.tools.search_manuals import search_manuals

_LOTO_RE = re.compile(r"LOTO(?:\s+Procedure)?\s+#?([A-Z]-\d+)", re.IGNORECASE)
_STEP_RE = re.compile(r"^\s*(?:Step\s+\d+:|\d+\.)\s+(.+)$", re.MULTILINE)


def search_manuals_v4(
    machine_id: str,
    alarm_code: str,
    q: str,
    top_k: int = 3,
) -> dict[str, Any]:
    """v4 contract adapter for search_manuals(machine_id, alarm_code, q)."""
    combined_query = f"{alarm_code} {q}".strip()
    raw = search_manuals(query=combined_query, machine=machine_id, top_k=top_k)
    passages = raw.get("passages", [])
    top = passages[0] if passages else None

    sop_id = top["source_id"] if top else None
    citation = (
        f"{top['source_id']} — {top['title']} (p. {top['page']})"
        if top
        else None
    )

    loto_ref = None
    steps: list[str] = []
    for p in passages:
        content = p.get("content", "")
        if loto_ref is None:
            m = _LOTO_RE.search(content)
            if m:
                loto_ref = f"LOTO-{m.group(1).upper()}"
        for step_match in _STEP_RE.findall(content):
            cleaned = step_match.strip()
            if cleaned and cleaned not in steps:
                steps.append(cleaned)

    return {
        "sop_id": sop_id,
        "loto_ref": loto_ref,
        "steps": steps,
        "citation": citation,
        "passages": passages,
        "sources": raw.get("sources", []),
    }


def get_cmms_history(asset_id: str, error_code: str | None = None, limit: int = 10) -> dict[str, Any]:
    """v4 contract adapter for get_cmms_history(asset_id, error_code)."""
    raw = get_maintenance_history(machine_id=asset_id, alarm_code=error_code, limit=limit)
    incidents = raw.get("incidents", [])
    top = incidents[0] if incidents else None
    return {
        "asset_id": asset_id.strip().upper(),
        "error_code": error_code.strip().upper() if error_code else None,
        "machine_found": raw.get("machine_found"),
        "machine": raw.get("machine"),
        "alarm": raw.get("alarm"),
        "incidents": incidents,
        "prior_fix": top["resolution"] if top else None,
        "mttr_min": top["recovery_time_min"] if top else None,
        "sources": raw.get("sources", []),
    }


def check_erp_inventory(part_no: str) -> dict[str, Any]:
    """v4 contract adapter for check_erp_inventory(part_no)."""
    raw = check_inventory(part_number=part_no)
    if not raw.get("found"):
        status = "NOT_FOUND"
    elif raw.get("available_quantity", 0) > 0:
        status = "IN_STOCK"
    else:
        status = "OUT_OF_STOCK"

    return {
        "part_no": raw.get("part_number", part_no.strip().upper()),
        "qty_in_stock": raw.get("quantity_in_stock", 0),
        "available_quantity": raw.get("available_quantity", 0),
        "warehouse_bin": raw.get("warehouse_location"),
        "status": status,
        "sources": raw.get("sources", []),
    }


def find_approved_alternates(part_no: str) -> dict[str, Any]:
    """v4 contract adapter for find_approved_alternates(part_no)."""
    raw = _find_alternates(part_number=part_no)
    enriched = [
        {
            **alt,
            "alt_part_no": alt["alternate_part_number"],
            "cert_id": alt["approval_ref"],
            "qty_in_stock": alt["quantity_in_stock"],
        }
        for alt in raw.get("alternates", [])
    ]
    top = enriched[0] if enriched else None
    return {
        "part_no": raw.get("primary_part_number"),
        "alt_part_no": top["alt_part_no"] if top else None,
        "cert_id": top["cert_id"] if top else None,
        "qty_in_stock": top["qty_in_stock"] if top else 0,
        "alternates": enriched,
        "sources": raw.get("sources", []),
    }


def get_supplier_lead_time(part_no: str) -> dict[str, Any]:
    """v4 contract adapter for get_supplier_lead_time(part_no)."""
    raw = _get_supplier_lead_time(part_number=part_no)
    if not raw.get("found"):
        return {
            "found": False,
            "part_no": part_no.strip().upper(),
            "vendor": None,
            "lead_time_hrs": None,
            "expedite": False,
            "sources": [],
        }
    return {
        "found": True,
        "part_no": raw["part_number"],
        "vendor": raw["supplier_name"],
        "lead_time_hrs": raw["standard_lead_time_days"] * 24,
        "expedited_lead_time_hrs": raw["expedited_lead_time_hours"],
        "expedite": raw["expedited_lead_time_hours"] > 0,
        "sources": raw.get("sources", []),
    }


def create_draft_work_order(
    asset_id: str,
    priority: str,
    loto_id: str,
    parts: list[dict[str, Any]],
    *,
    alarm_code: str = "E-914",
    title: str | None = None,
    recommended_option: str = "Staged recovery plan pending human confirmation",
    estimated_recovery_min: int = 35,
    execution_steps: list[dict[str, Any]] | None = None,
    sources: list[str] | None = None,
    assignee: str | None = "M. Vasquez (#4091)",
    work_order_id: str | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:
    """v4 contract adapter for create_draft_work_order(asset_id, priority, loto_id, parts[])."""
    normalized_parts = [
        {
            "part_number": str(p.get("part_number") or p.get("part_no") or "").strip().upper(),
            "quantity": int(p.get("quantity", 1)),
        }
        for p in parts
    ]
    cleaned_sources = sources if sources else [f"LOTO-{loto_id.strip().upper()}"]
    result = draft_work_order(
        machine_id=asset_id,
        alarm_code=alarm_code,
        title=title or f"{asset_id.strip().upper()} {alarm_code.strip().upper()} recovery draft",
        recommended_option=recommended_option,
        estimated_recovery_min=estimated_recovery_min,
        loto_procedure_id=loto_id,
        parts_requested=normalized_parts,
        execution_steps=execution_steps or [{"step": 1, "instruction": f"Zero-energy verification (LOTO #{loto_id})"}],
        sources=cleaned_sources,
        priority=priority,
        assignee=assignee,
        work_order_id=work_order_id,
        session_id=session_id,
    )
    return {
        "draft_wo_id": result["draft_wo_id"],
        "status": result["status"],
        "confirmation_token": result["confirmation_token"],
        "expected_confirmation_phrase": result["expected_confirmation_phrase"],
        "token_expires_at": result["token_expires_at"],
        "parts_reserved": False,
        "requires_human_approval": True,
    }
