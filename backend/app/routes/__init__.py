"""FastAPI route modules for the C.O.R.E. technician dashboard."""

from backend.app.routes.incidents import router as incidents_router
from backend.app.routes.work_orders import router as work_orders_router

__all__ = ["incidents_router", "work_orders_router"]
