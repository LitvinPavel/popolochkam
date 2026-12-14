"""Tests for the local PostgreSQL authentication router (/api/auth/*)."""

import pytest

from app.routers import auth_proxy


@pytest.fixture(autouse=True)
def reset_auth_rate_limiter():
    auth_proxy.auth_rate_limiter._hits.clear()
    yield
    auth_proxy.auth_rate_limiter._hits.clear()


@pytest.mark.asyncio
async def test_signup_login_refresh_and_logout_revocation(db_client):
    signup_resp = await db_client.post(
        "/api/auth/signup",
        json={"email": "Pavel@Example.com", "password": "secret-password"},
    )
    assert signup_resp.status_code == 200
    session = signup_resp.json()
    assert session["token_type"] == "bearer"
    assert session["user"]["email"] == "pavel@example.com"
    access_token = session["access_token"]
    refresh_token = session["refresh_token"]

    me_resp = await db_client.get(
        "/api/auth/user",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "pavel@example.com"

    dup_resp = await db_client.post(
        "/api/auth/signup",
        json={"email": "pavel@example.com", "password": "secret-password"},
    )
    assert dup_resp.status_code == 400

    login_resp = await db_client.post(
        "/api/auth/token?grant_type=password",
        json={"email": "pavel@example.com", "password": "secret-password"},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["user"]["email"] == "pavel@example.com"

    refresh_resp = await db_client.post(
        "/api/auth/token?grant_type=refresh_token",
        json={"refresh_token": refresh_token},
    )
    assert refresh_resp.status_code == 200
    assert refresh_resp.json()["access_token"]

    # Logout increments token_version and revokes previously issued tokens.
    logout_resp = await db_client.post(
        "/api/auth/logout",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert logout_resp.status_code == 200

    revoked_me = await db_client.get(
        "/api/auth/user",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert revoked_me.status_code == 401

    revoked_refresh = await db_client.post(
        "/api/auth/token?grant_type=refresh_token",
        json={"refresh_token": refresh_token},
    )
    assert revoked_refresh.status_code == 401


@pytest.mark.asyncio
async def test_login_rejects_wrong_password(db_client):
    await db_client.post(
        "/api/auth/signup",
        json={"email": "user2@example.com", "password": "correct-password"},
    )
    bad_resp = await db_client.post(
        "/api/auth/token?grant_type=password",
        json={"email": "user2@example.com", "password": "wrong-password"},
    )
    assert bad_resp.status_code == 400
