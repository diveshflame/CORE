"""Registered agent tools for C.O.R.E.

Hard safety rule: approve_work_order MUST NEVER be imported or registered here.
"""

from backend.tools.check_inventory import check_inventory
from backend.tools.draft_work_order import draft_work_order
from backend.tools.find_approved_alternates import find_approved_alternates
from backend.tools.get_maintenance_history import get_maintenance_history
from backend.tools.get_supplier_lead_time import get_supplier_lead_time
from backend.tools.search_manuals import search_manuals

AGENT_TOOLS = [
    search_manuals,
    get_maintenance_history,
    check_inventory,
    find_approved_alternates,
    get_supplier_lead_time,
    draft_work_order,
]

__all__ = [
    "AGENT_TOOLS",
    "search_manuals",
    "get_maintenance_history",
    "check_inventory",
    "find_approved_alternates",
    "get_supplier_lead_time",
    "draft_work_order",
]
