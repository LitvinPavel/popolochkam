"""Shared pytest fixtures for the PoPoLochkam backend test suite.

Tests require a PostgreSQL database (JSONB/UUID columns are Postgres-specific).
Point ``DATABASE_URL`` or ``TEST_DATABASE_URL`` at a disposable database, for
example::

    DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/popolochkam pytest

No AI or Supabase credentials are required: external calls are mocked or the
static test token is used.
"""

import os

os.environ.setdefault("API_TOKEN", "TEST_TOKEN")
os.environ.setdefault("AI_SYNC_PROCESS", "false")

TEST_DATABASE_URL = (
    os.getenv("TEST_DATABASE_URL")
    or os.getenv("DATABASE_URL")
    or "postgresql+asyncpg://postgres:postgres@localhost:5432/popolochkam"
)
# Keep the application and the test fixtures on the same disposable database.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.auth import AuthUser, get_current_user  # noqa: E402
from app.deps import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402


@pytest.fixture
async def db_engine():
    """Fresh schema for each test, bound to the current event loop."""

    engine = create_async_engine(TEST_DATABASE_URL, echo=False, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()


@pytest.fixture
async def db_session_factory(db_engine):
    return async_sessionmaker(bind=db_engine, expire_on_commit=False)


@pytest.fixture
async def client():
    """ASGI client without a database override (for auth proxy tests)."""

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def db_client(db_session_factory):
    """ASGI client whose get_db dependency uses the test database."""

    async def override_get_db():
        async with db_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def auth_headers():
    token = os.getenv("API_TOKEN", "TEST_TOKEN")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def as_user():
    """Switch the authenticated user for routes that depend on get_current_user."""

    def _set(user_id: str | None) -> None:
        app.dependency_overrides[get_current_user] = lambda: AuthUser(user_id=user_id)

    try:
        yield _set
    finally:
        app.dependency_overrides.pop(get_current_user, None)
