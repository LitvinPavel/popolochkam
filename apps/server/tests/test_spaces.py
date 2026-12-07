import uuid

import pytest


@pytest.mark.asyncio
async def test_shared_space_workflow_and_isolation(db_client, as_user):
    # User A creates a shared space
    as_user("space-owner-a")
    create_space_resp = await db_client.post(
        "/api/v1/spaces",
        json={"name": "Семья", "ai_routing_hint": "покупки, дом"},
    )
    assert create_space_resp.status_code == 201
    space = create_space_resp.json()
    space_id = space["id"]
    assert space["role"] == "owner"
    assert space["member_count"] == 1

    # User A creates an invite link
    invite_resp = await db_client.post(f"/api/v1/spaces/{space_id}/invites", json={})
    assert invite_resp.status_code == 201
    token = invite_resp.json()["token"]

    # User B views and accepts the invite
    as_user("space-member-b")
    info_resp = await db_client.get(f"/api/v1/spaces/invites/{token}")
    assert info_resp.status_code == 200
    assert info_resp.json()["space_name"] == "Семья"
    assert info_resp.json()["already_member"] is False

    accept_resp = await db_client.post(f"/api/v1/spaces/invites/{token}/accept")
    assert accept_resp.status_code == 200
    assert accept_resp.json()["role"] == "member"
    assert accept_resp.json()["member_count"] == 2

    # User A creates a note inside the shared space
    as_user("space-owner-a")
    note_resp = await db_client.post(
        "/api/v1/notes/text",
        json={
            "client_id": str(uuid.uuid4()),
            "text": "Купить молоко и хлеб",
            "source": "app",
            "space_id": space_id,
        },
    )
    assert note_resp.status_code == 201
    note_id = note_resp.json()["id"]
    assert note_resp.json()["space_id"] == space_id
    assert note_resp.json()["space_name"] == "Семья"

    # User B can see the note, add an action item, and toggle it
    as_user("space-member-b")
    list_resp = await db_client.get("/api/v1/notes", params={"space_id": space_id})
    assert list_resp.status_code == 200
    assert [n["id"] for n in list_resp.json()] == [note_id]

    add_action_resp = await db_client.post(
        f"/api/v1/notes/{note_id}/actions",
        json={"id": "act-1", "text": "Купить сыр"},
    )
    assert add_action_resp.status_code == 200
    assert any(item["id"] == "act-1" for item in add_action_resp.json()["action_items"])

    toggle_resp = await db_client.post(
        f"/api/v1/notes/{note_id}/actions/act-1/toggle",
        json={"done": True},
    )
    assert toggle_resp.status_code == 200
    toggled = next(i for i in toggle_resp.json()["action_items"] if i["id"] == "act-1")
    assert toggled["done"] is True
    assert toggled["completed_by"] == "space-member-b"

    activity_resp = await db_client.get(f"/api/v1/notes/{note_id}/activity")
    assert activity_resp.status_code == 200
    actions = [a["action"] for a in activity_resp.json()]
    assert "action_completed" in actions
    assert "action_added" in actions

    # User C (not a member) cannot access the space or note
    as_user("outsider-c")
    outsider_list = await db_client.get("/api/v1/notes", params={"space_id": space_id})
    assert outsider_list.status_code == 403
    outsider_note = await db_client.get(f"/api/v1/notes/{note_id}")
    assert outsider_note.status_code == 404
