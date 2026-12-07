import uuid

import pytest


@pytest.mark.asyncio
async def test_notes_are_isolated_between_users(db_client, as_user):
    client_id = str(uuid.uuid4())
    payload = {
        "client_id": client_id,
        "text": "Заметка пользователя A",
        "hint_tag": "личное",
        "source": "app",
    }

    as_user("notes-user-a")
    resp = await db_client.post("/api/v1/notes/text", json=payload)
    assert resp.status_code == 201
    note_id = resp.json()["id"]

    # User B must not see, read, modify or delete user A's note.
    as_user("notes-user-b")
    list_resp = await db_client.get("/api/v1/notes")
    assert list_resp.status_code == 200
    assert list_resp.json() == []

    get_resp = await db_client.get(f"/api/v1/notes/{note_id}")
    assert get_resp.status_code == 404

    patch_resp = await db_client.patch(
        f"/api/v1/notes/{note_id}", json={"title": "Захвачено"}
    )
    assert patch_resp.status_code == 404

    delete_resp = await db_client.delete(f"/api/v1/notes/{note_id}")
    assert delete_resp.status_code == 404

    # Reusing another user's client_id is forbidden instead of returning their note.
    duplicate_resp = await db_client.post("/api/v1/notes/text", json=payload)
    assert duplicate_resp.status_code == 403

    # User A still owns the untouched note.
    as_user("notes-user-a")
    get_resp = await db_client.get(f"/api/v1/notes/{note_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["title"] == "Заметка пользователя A"

    list_resp = await db_client.get("/api/v1/notes")
    assert list_resp.status_code == 200
    assert [item["id"] for item in list_resp.json()] == [note_id]
