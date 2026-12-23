import asyncio
from collections.abc import AsyncGenerator
import errno
import os
import socket

from sqlalchemy import text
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
DATABASE_URL = (
    DATABASE_URL.replace("&channel_binding=require", "")
    .replace("channel_binding=require&", "")
    .replace("?channel_binding=require", "")
)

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

_schema_ready = False
_schema_lock = asyncio.Lock()


async def ensure_schema_initialized(force: bool = False) -> None:
    global _schema_ready
    if _schema_ready and not force:
        return
    async with _schema_lock:
        if _schema_ready and not force:
            return
        from .models import Base

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(text("ALTER TABLE notes ADD COLUMN IF NOT EXISTS user_id VARCHAR(64)"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_notes_user_id ON notes (user_id)"))
            await conn.execute(text("ALTER TABLE notes ADD COLUMN IF NOT EXISTS due_at TIMESTAMPTZ"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_notes_due_at ON notes (due_at)"))
            await conn.execute(text("ALTER TABLE notes ADD COLUMN IF NOT EXISTS kind VARCHAR(16) NOT NULL DEFAULT 'note'"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_notes_kind ON notes (kind)"))
            await conn.execute(text("ALTER TABLE notes ADD COLUMN IF NOT EXISTS merge_candidate_note_id UUID"))
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_notes_merge_candidate_note_id "
                    "ON notes (merge_candidate_note_id)"
                )
            )
            await conn.execute(text("ALTER TABLE notes ADD COLUMN IF NOT EXISTS space_id UUID"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_notes_space_id ON notes (space_id)"))
            await conn.execute(text("ALTER TABLE notes ADD COLUMN IF NOT EXISTS created_by VARCHAR(64)"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_notes_created_by ON notes (created_by)"))
            await conn.execute(text("ALTER TABLE notes ADD COLUMN IF NOT EXISTS updated_by VARCHAR(64)"))
            await conn.execute(
                text("ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1")
            )
            await conn.execute(
                text("ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(32) NOT NULL DEFAULT 'user'")
            )
            await conn.execute(
                text("ALTER TABLE brain_memory_files ADD COLUMN IF NOT EXISTS drive_file_id VARCHAR(128)")
            )
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_brain_memory_files_drive_file_id "
                    "ON brain_memory_files (drive_file_id)"
                )
            )
            await conn.execute(
                text("ALTER TABLE brain_memory_files ADD COLUMN IF NOT EXISTS drive_mime_type VARCHAR(128)")
            )
            await conn.execute(
                text("ALTER TABLE brain_memory_files ADD COLUMN IF NOT EXISTS drive_modified_time TIMESTAMPTZ")
            )
            await conn.execute(
                text("ALTER TABLE brain_memory_files ADD COLUMN IF NOT EXISTS content_hash VARCHAR(64)")
            )
            await conn.execute(
                text("ALTER TABLE brain_memory_files ADD COLUMN IF NOT EXISTS last_synced_at TIMESTAMPTZ")
            )
            await conn.execute(
                text(
                    "ALTER TABLE brain_memory_files ADD COLUMN IF NOT EXISTS sync_status VARCHAR(24) "
                    "NOT NULL DEFAULT 'local'"
                )
            )
            await conn.execute(
                text("ALTER TABLE brain_memory_files ADD COLUMN IF NOT EXISTS sync_error TEXT")
            )
            await conn.execute(
                text("ALTER TABLE brain_threads ADD COLUMN IF NOT EXISTS space_id UUID")
            )
            await conn.execute(
                text("CREATE INDEX IF NOT EXISTS ix_brain_threads_space_id ON brain_threads (space_id)")
            )
            await conn.execute(
                text("ALTER TABLE brain_categories ADD COLUMN IF NOT EXISTS pinned_doc_ids JSONB NOT NULL DEFAULT '[]'::jsonb")
            )
            await conn.execute(
                text("ALTER TABLE brain_categories ADD COLUMN IF NOT EXISTS rag_scopes JSONB NOT NULL DEFAULT '[]'::jsonb")
            )
            await conn.execute(
                text("ALTER TABLE brain_categories ADD COLUMN IF NOT EXISTS model_override VARCHAR(96)")
            )
            await conn.execute(
                text("ALTER TABLE brain_categories ADD COLUMN IF NOT EXISTS flags JSONB NOT NULL DEFAULT '{}'::jsonb")
            )
            await conn.execute(
                text("ALTER TABLE brain_threads ADD COLUMN IF NOT EXISTS system_prompt TEXT NOT NULL DEFAULT ''")
            )
            await conn.execute(
                text("ALTER TABLE brain_threads ADD COLUMN IF NOT EXISTS pinned_doc_ids JSONB NOT NULL DEFAULT '[]'::jsonb")
            )
            await conn.execute(
                text("ALTER TABLE brain_threads ADD COLUMN IF NOT EXISTS rag_scopes JSONB NOT NULL DEFAULT '[]'::jsonb")
            )
            await conn.execute(
                text("ALTER TABLE brain_threads ADD COLUMN IF NOT EXISTS model_override VARCHAR(96)")
            )
            await conn.execute(
                text("ALTER TABLE brain_threads ADD COLUMN IF NOT EXISTS flags JSONB NOT NULL DEFAULT '{}'::jsonb")
            )
            await conn.execute(
                text("ALTER TABLE user_profiles ADD COLUMN IF NOT EXISTS telegram_chat_id VARCHAR(64)")
            )
            await conn.execute(
                text("ALTER TABLE user_profiles ADD COLUMN IF NOT EXISTS telegram_link_token VARCHAR(64)")
            )
            await conn.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ix_user_profiles_tg_chat "
                    "ON user_profiles (telegram_chat_id) WHERE telegram_chat_id IS NOT NULL"
                )
            )
            await conn.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ix_user_profiles_tg_token "
                    "ON user_profiles (telegram_link_token) WHERE telegram_link_token IS NOT NULL"
                )
            )
            await conn.execute(
                text(
                    "UPDATE notes SET created_by = user_id "
                    "WHERE created_by IS NULL AND user_id IS NOT NULL"
                )
            )
        _schema_ready = True


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
