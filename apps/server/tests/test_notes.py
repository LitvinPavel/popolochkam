import uuid

import httpx
import pytest

from app.models import Note, NoteStatus
from app.worker import process_note


@pytest.mark.asyncio
async def test_health(db_client: httpx.AsyncClient):
    resp = await db_client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_missing_auth(db_client: httpx.AsyncClient):
    resp = await db_client.get("/api/v1/notes")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_create_audio_note_idempotent(db_client: httpx.AsyncClient, auth_headers):
    client_id = str(uuid.uuid4())
    files = {"file": ("audio.webm", b"FAKEAUDIO", "audio/webm")}
    data = {
        "client_id": client_id,
        "source": "app",
        "recorded_at": "2026-11-30T12:00:00Z",
        "duration_sec": 5,
        "hint_tag": "идея",
    }
    resp1 = await db_client.post(
        "/api/v1/notes/audio", data=data, files=files, headers=auth_headers
    )
    assert resp1.status_code == 201
    note1 = resp1.json()
    assert note1["tags"] == ["идея"]
    assert note1["audio_url"] == f"/api/v1/notes/{note1['id']}/audio"

    resp2 = await db_client.post(
        "/api/v1/notes/audio", data=data, files=files, headers=auth_headers
    )
    assert resp2.status_code == 201
    note2 = resp2.json()
    assert note1["id"] == note2["id"]

    audio_resp = await db_client.get(note1["audio_url"], headers=auth_headers)
    assert audio_resp.status_code == 200
    assert audio_resp.content == b"FAKEAUDIO"


@pytest.mark.asyncio
async def test_text_note_crud_and_worker(
    db_client: httpx.AsyncClient,
    db_session_factory,
    auth_headers,
    monkeypatch,
):
    async def fake_structure_text_with_ai(
        transcript,
        existing_tags=None,
        custom_instructions=None,
        existing_notes=None,
    ):
        return {
            "raw_transcript": transcript,
            "title": "Проверить интеграцию",
            "summary": "Проверить интеграцию воркера и бэкенда.",
            "action_items": [{"id": "a-1", "text": "Проверить", "done": False}],
            "ai_questions": [],
            "tags": ["разработка", "готово"],
            "target_note_id": None,
            "due_at": None,
        }

    # The AI pipeline must not call Gemini/Groq in tests (no API keys).
    monkeypatch.setattr("app.worker.structure_text_with_ai", fake_structure_text_with_ai)

    client_id = str(uuid.uuid4())
    payload = {
        "client_id": client_id,
        "text": "Проверить интеграцию воркера и бэкенда.",
        "hint_tag": "разработка",
        "source": "app",
    }
    resp1 = await db_client.post("/api/v1/notes/text", json=payload, headers=auth_headers)
    assert resp1.status_code == 201
    note = resp1.json()
    assert note["status"] == "queued"
    assert note["tags"] == ["разработка"]

    resp_dup = await db_client.post("/api/v1/notes/text", json=payload, headers=auth_headers)
    assert resp_dup.status_code == 201
    assert resp_dup.json()["id"] == note["id"]

    async with db_session_factory() as session:
        db_note = await session.get(Note, uuid.UUID(note["id"]))
        assert db_note is not None
        await process_note(session, db_note)
        assert db_note.status == NoteStatus.structured.value
        assert "разработка" in db_note.tags
        assert db_note.title == "Проверить интеграцию"

    patch_resp = await db_client.patch(
        f"/api/v1/notes/{note['id']}",
        json={"tags": ["разработка", "готово"]},
        headers=auth_headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["tags"] == ["разработка", "готово"]

    reprocess_resp = await db_client.post(
        f"/api/v1/notes/{note['id']}/reprocess", headers=auth_headers
    )
    assert reprocess_resp.status_code == 200
    assert reprocess_resp.json()["status"] == "queued"

    del_resp = await db_client.delete(f"/api/v1/notes/{note['id']}", headers=auth_headers)
    assert del_resp.status_code == 204

    get_resp = await db_client.get(f"/api/v1/notes/{note['id']}", headers=auth_headers)
    assert get_resp.status_code == 404
