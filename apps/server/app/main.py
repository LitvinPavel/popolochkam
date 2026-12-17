import asyncio
import logging
import os
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .auth import get_current_user, require_superadmin
from .deps import ensure_schema_initialized, get_db
from .routers import auth_proxy, brain, faq, integrations, notes, profile, spaces
from .services.drive_brain_sync import launch_drive_sync_loop
from .worker import launch_worker

logger = logging.getLogger(__name__)

app = FastAPI(
    title="PoPoLochkam Backend",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

CAPACITOR_ORIGINS = [
    "https://localhost",
    "http://localhost",
    "capacitor://localhost",
]

cors_origins = [
    origin.strip()
    for origin in (os.getenv("CORS_ORIGINS") or "").split(",")
    if origin.strip()
]
if cors_origins:
    for cap_origin in CAPACITOR_ORIGINS:
        if cap_origin not in cors_origins:
            cors_origins.append(cap_origin)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# Public auth endpoints (local PostgreSQL auth)
app.include_router(
    auth_proxy.router,
    prefix="/api/auth",
)

# Public FAQ assistant (no auth required)
app.include_router(
    faq.router,
    prefix="/api/public/faq",
)

# External capture integrations (Telegram webhook)
app.include_router(
    integrations.router,
    prefix="/api/integrations",
)

# Protected routers
app.include_router(
    notes.router,
    prefix="/api/v1/notes",
    dependencies=[Depends(get_current_user)],
)
app.include_router(
    profile.router,
    prefix="/api/v1/profile",
    dependencies=[Depends(get_current_user)],
)
app.include_router(
    spaces.router,
    prefix="/api/v1/spaces",
    dependencies=[Depends(get_current_user)],
)
app.include_router(
    brain.router,
    prefix="/api/v1/brain",
    dependencies=[Depends(require_superadmin)],
)


# Health check (no auth required)
@app.get("/health")
@app.get("/api/health")
async def health(db=Depends(get_db)):
    try:
        await ensure_schema_initialized()
        await db.execute(text("SELECT 1"))
        return {"status": "ok"}
    except Exception as exc:
        logger.exception("Health check DB error")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "error", "detail": str(exc)},
        )


# Startup: initialize schema and optionally launch background worker
@app.on_event("startup")
async def startup_event():
    try:
        await ensure_schema_initialized(force=True)
    except Exception:
        logger.exception("Failed to initialize database schema on startup")

    sync_ai = os.getenv("AI_SYNC_PROCESS", "true").strip().lower() in {"1", "true", "yes"}
    if not os.getenv("VERCEL") and not sync_ai:
        asyncio.create_task(launch_worker())
    if not os.getenv("VERCEL"):
        asyncio.create_task(launch_drive_sync_loop())


# Serve built Vite SPA on Layero / fullstack single-server deployments
_CLIENT_DIST_DIR = Path(__file__).resolve().parents[2] / "client" / "dist"
if _CLIENT_DIST_DIR.is_dir():
    _ASSETS_DIR = _CLIENT_DIST_DIR / "assets"
    if _ASSETS_DIR.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_ASSETS_DIR)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (_CLIENT_DIST_DIR / full_path).resolve()
        if (
            full_path
            and candidate.is_file()
            and str(candidate).startswith(str(_CLIENT_DIST_DIR.resolve()))
        ):
            return FileResponse(str(candidate))
        index_file = _CLIENT_DIST_DIR / "index.html"
        if index_file.is_file():
            return FileResponse(str(index_file))
        raise HTTPException(status_code=404, detail="Frontend build not found")
