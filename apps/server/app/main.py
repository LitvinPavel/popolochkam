import asyncio
import logging
import os

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text

from .deps import engine, get_db
from .routers import notes
from .worker import launch_worker

logger = logging.getLogger(__name__)

app = FastAPI(
    title="PoPoLochkam Backend",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

# ----- Authentication -----
security = HTTPBearer(auto_error=False)
API_TOKEN = os.getenv("API_TOKEN") or os.getenv("API_SECRET_KEY") or "TEST_TOKEN"


def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if not credentials or credentials.credentials != API_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API token",
        )
    return True


# Include routers (protected by token)
app.include_router(
    notes.router,
    prefix="/api/v1/notes",
    dependencies=[Depends(verify_token)],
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
    except Exception:
        logger.exception("Failed to initialize database schema on startup")

    # Serverless functions on Vercel terminate after responding, so skip infinite worker loop there
    if not os.getenv("VERCEL"):
        asyncio.create_task(launch_worker())
