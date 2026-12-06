"""FastAPI route modules for the C.O.R.E. technician dashboard."""

from backend.app.routes.auth import router as auth_router
from backend.app.routes.incidents import router as incidents_router
from backend.app.routes.voice import router as voice_router
from backend.app.routes.work_orders import router as work_orders_router

__all__ = ["auth_router", "incidents_router", "voice_router", "work_orders_router"]
