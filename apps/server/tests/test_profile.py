import pytest


@pytest.mark.asyncio
async def test_profile_defaults_and_update(db_client, as_user):
    as_user("profile-user-a")

    resp = await db_client.get("/api/v1/profile")
    assert resp.status_code == 200
    assert resp.json() == {"ai_instructions": "", "ai_instructions_enabled": True}

    resp = await db_client.put(
        "/api/v1/profile",
        json={"ai_instructions": "  Пиши кратко  ", "ai_instructions_enabled": False},
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "ai_instructions": "Пиши кратко",
        "ai_instructions_enabled": False,
    }

    resp = await db_client.get("/api/v1/profile")
    assert resp.status_code == 200
    assert resp.json() == {
        "ai_instructions": "Пиши кратко",
        "ai_instructions_enabled": False,
    }


@pytest.mark.asyncio
async def test_profiles_are_isolated_between_users(db_client, as_user):
    as_user("profile-user-a")
    await db_client.put(
        "/api/v1/profile",
        json={"ai_instructions": "Инструкции A", "ai_instructions_enabled": True},
    )

    as_user("profile-user-b")
    resp = await db_client.get("/api/v1/profile")
    assert resp.status_code == 200
    assert resp.json() == {"ai_instructions": "", "ai_instructions_enabled": True}

    await db_client.put(
        "/api/v1/profile",
        json={"ai_instructions": "Инструкции B", "ai_instructions_enabled": False},
    )

    as_user("profile-user-a")
    resp = await db_client.get("/api/v1/profile")
    assert resp.json() == {
        "ai_instructions": "Инструкции A",
        "ai_instructions_enabled": True,
    }

    as_user("profile-user-b")
    resp = await db_client.get("/api/v1/profile")
    assert resp.json() == {
        "ai_instructions": "Инструкции B",
        "ai_instructions_enabled": False,
    }
