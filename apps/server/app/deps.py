from collections.abc import AsyncGenerator
import errno
import os
import socket

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

if os.getenv("VERCEL"):
    _orig_getaddrinfo = socket.getaddrinfo

    def _getaddrinfo_with_ipv4_fallback(host, port, family=0, type=0, proto=0, flags=0):
        try:
            return _orig_getaddrinfo(host, port, family, type, proto, flags)
        except OSError as exc:
            if exc.errno == errno.EBUSY and family == socket.AF_UNSPEC:
                return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)
            raise

    socket.getaddrinfo = _getaddrinfo_with_ipv4_fallback

raw_database_url = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@db:5432/popolochkam",
)
if raw_database_url.startswith("postgres://"):
    DATABASE_URL = raw_database_url.replace("postgres://", "postgresql+asyncpg://", 1)
elif raw_database_url.startswith("postgresql://"):
    DATABASE_URL = raw_database_url.replace("postgresql://", "postgresql+asyncpg://", 1)
else:
    DATABASE_URL = raw_database_url

# asyncpg uses `ssl=require` rather than libpq's `sslmode=require`, and rejects `channel_binding`
if "sslmode=" in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("sslmode=", "ssl=")
DATABASE_URL = DATABASE_URL.replace("&channel_binding=require", "").replace("channel_binding=require&", "").replace("?channel_binding=require", "")

connect_args: dict = {}
if "pooler.supabase.com" in DATABASE_URL or "-pooler." in DATABASE_URL:
    connect_args["statement_cache_size"] = 0

engine_kwargs: dict = {
    "echo": False,
    "future": True,
    "connect_args": connect_args,
}
if os.getenv("VERCEL"):
    engine_kwargs["poolclass"] = NullPool

engine = create_async_engine(DATABASE_URL, **engine_kwargs)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
