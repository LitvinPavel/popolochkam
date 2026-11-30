import os
import uuid

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

os.environ.setdefault("API_TOKEN", "TEST_TOKEN")

from app.main import app  # noqa: E402
from app.models import Base, NoteStatus  # noqa: E402
from app.worker import process_note  # noqa: E402

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    os.getenv("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/popolochkam"),
)

engine: AsyncEngine = create_async_engine(TEST_DATABASE_URL, echo=False)
TestSessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture(scope="session", autouse=True)
async def prepare_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def auth_headers():
    token = os.getenv("API_TOKEN", "TEST_TOKEN")
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_health(client: httpx.AsyncClient):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_missing_auth(client: httpx.AsyncClient):
    resp = await client.get("/api/v1/notes")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_create_audio_note_idempotent(client: httpx.AsyncClient, auth_headers):
    client_id = str(uuid.uuid4())
    files = {"file": ("audio.webm", b"FAKEAUDIO", "audio/webm")}
    data = {
        "client_id": client_id,
        "source": "app",
        "recorded_at": "2026-11-30T12:00:00Z",
        "duration_sec": 5,
        "hint_tag": "идея",
    }
    resp1 = await client.post("/api/v1/notes/audio", data=data, files=files, headers=auth_headers)
    assert resp1.status_code == 201
    note1 = resp1.json()
    assert note1["tags"] == ["идея"]
    assert note1["audio_url"] == f"/api/v1/notes/{note1['id']}/audio"

    resp2 = await client.post("/api/v1/notes/audio", data=data, files=files, headers=auth_headers)
    assert resp2.status_code == 201
    note2 = resp2.json()
    assert note1["id"] == note2["id"]

    audio_resp = await client.get(note1["audio_url"], headers=auth_headers)
    assert audio_resp.status_code == 200
    assert audio_resp.content == b"FAKEAUDIO"


@pytest.mark.asyncio
async def test_text_note_crud_and_worker(client: httpx.AsyncClient, auth_headers):
    client_id = str(uuid.uuid4())
    payload = {
        "client_id": client_id,
        "text": "Проверить интеграцию воркера и бэкенда.",
        "hint_tag": "разработка",
        "source": "app",
    }
    resp1 = await client.post("/api/v1/notes/text", json=payload, headers=auth_headers)
    assert resp1.status_code == 201
    note = resp1.json()
    assert note["status"] == "queued"
    assert note["tags"] == ["разработка"]

    resp_dup = await client.post("/api/v1/notes/text", json=payload, headers=auth_headers)
    assert resp_dup.status_code == 201
    assert resp_dup.json()["id"] == note["id"]

    async with TestSessionLocal() as session:
        db_note = await session.get(Note, uuid.UUID(note["id"]))
        assert db_note is not None
        await process_note(session, db_note)
        assert db_note.status == NoteStatus.structured.value
        assert "разработка" in db_note.tags

    patch_resp = await client.patch(
        f"/api/v1/notes/{note['id']}",
        json={"tags": ["разработка", "готово"]},
        headers=auth_headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["tags"] == ["разработка", "готово"]

    reprocess_resp = await client.post(f"/api/v1/notes/{note['id']}/reprocess", headers=auth_headers)
    assert reprocess_resp.status_code == 200
    assert reprocess_resp.json()["status"] == "queued"

    del_resp = await client.delete(f"/api/v1/notes/{note['id']}", headers=auth_headers)
    assert del_resp.status_code == 204

    get_resp = await client.get(f"/api/v1/notes/{note['id']}", headers=auth_headers)
    assert get_resp.status_code == 404
