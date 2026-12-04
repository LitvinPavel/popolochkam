import asyncio
import logging
import os
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .auth import get_current_user
from .deps import engine, get_db
from .routers import auth_proxy, notes, profile
from .worker import launch_worker

logger = logging.getLogger(__name__)

app = FastAPI(
    title="PoPoLochkam Backend",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

cors_origins = [
    origin.strip()
    for origin in (os.getenv("CORS_ORIGINS") or "").split(",")
    if origin.strip()
]
if cors_origins:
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


# Health check (no auth required)
@app.get("/health")
@app.get("/api/health")
async def health(db=Depends(get_db)):
    try:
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
    from .models import Base

    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(text("ALTER TABLE notes ADD COLUMN IF NOT EXISTS user_id VARCHAR(64)"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_notes_user_id ON notes (user_id)"))
            await conn.execute(text("ALTER TABLE notes ADD COLUMN IF NOT EXISTS due_at TIMESTAMPTZ"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_notes_due_at ON notes (due_at)"))
    except Exception:
        logger.exception("Failed to initialize database schema on startup")

    sync_ai = os.getenv("AI_SYNC_PROCESS", "true").strip().lower() in {"1", "true", "yes"}
    if not os.getenv("VERCEL") and not sync_ai:
        asyncio.create_task(launch_worker())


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
