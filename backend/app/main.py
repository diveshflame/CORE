from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import sys
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

# Ensure repository root is importable when running `cd backend && uvicorn app.main:app`
_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from backend.app.config import settings
from backend.app.routes import auth_router, incidents_router, voice_router, work_orders_router
from backend.db.session import engine, init_db


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


app = FastAPI(title="C.O.R.E. Backend", version="0.3.0", lifespan=_lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

health_router = APIRouter()


@health_router.get("/health")
def health() -> JSONResponse:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "service": "core-backend", "database": "error"},
        )
    return JSONResponse(
        status_code=200,
        content={"status": "ok", "service": "core-backend", "database": "ok"},
    )


app.include_router(health_router)
app.include_router(health_router, prefix="/api")
app.include_router(auth_router)
app.include_router(incidents_router)
app.include_router(voice_router)
app.include_router(work_orders_router)


def _resolve_static_dir() -> Path | None:
    candidate = Path(settings.static_dir) if settings.static_dir else Path(_REPO_ROOT) / "frontend" / "dist"
    resolved = candidate.resolve()
    if (resolved / "index.html").is_file():
        return resolved
    return None


_STATIC_DIR = _resolve_static_dir()
if _STATIC_DIR is not None:
    _ASSETS_DIR = _STATIC_DIR / "assets"
    if _ASSETS_DIR.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_ASSETS_DIR)), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        if full_path:
            requested = (_STATIC_DIR / full_path).resolve()
            if requested.is_file() and _STATIC_DIR in requested.parents:
                return FileResponse(requested)
        return FileResponse(_STATIC_DIR / "index.html")
