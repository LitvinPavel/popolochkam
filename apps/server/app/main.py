import asyncio
import logging
import os

from fastapi import Depends, FastAPI, status
from fastapi.responses import JSONResponse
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

# Public auth proxy (same-origin Supabase Auth)
app.include_router(
    auth_proxy.router,
    prefix="/api/auth",
)

# Include routers (protected by Supabase JWT or static API token)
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


# Startup: initialize schema and launch background worker (local/VPS only)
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

    # Serverless functions on Vercel terminate after responding, so skip infinite worker loop there
    if not os.getenv("VERCEL"):
        asyncio.create_task(launch_worker())
