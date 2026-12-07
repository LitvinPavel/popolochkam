"""Tests for the same-origin Supabase auth proxy router.

Supabase HTTP calls are replaced with an in-memory fake, so no real Supabase
project or keys are needed.
"""

from types import SimpleNamespace

import httpx
import pytest

from app.routers import auth_proxy


class FakeResponse:
    def __init__(self, status_code=200, content=b'{"ok": true}', headers=None):
        self.status_code = status_code
        self.content = content
        self.headers = headers or {"content-type": "application/json"}


def install_fake_httpx(monkeypatch, *, response=None, error=None):
    calls: list[dict] = []

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            self.timeout = kwargs.get("timeout")

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def request(self, method, url, *, params=None, json=None, headers=None):
            calls.append(
                {
                    "method": method,
                    "url": url,
                    "params": params,
                    "json": json,
                    "headers": headers,
                    "timeout": self.timeout,
                }
            )
            if error is not None:
                raise error
            return response or FakeResponse()

    fake_httpx = SimpleNamespace(
        AsyncClient=FakeAsyncClient,
        HTTPError=httpx.HTTPError,
    )
    monkeypatch.setattr(auth_proxy, "httpx", fake_httpx)
    return calls


@pytest.fixture
def supabase_env(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://project.supabase.co/")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "test-anon-key")
    monkeypatch.delenv("VITE_SUPABASE_URL", raising=False)
    monkeypatch.delenv("VITE_SUPABASE_ANON_KEY", raising=False)


@pytest.mark.asyncio
async def test_token_proxy_forwards_request(client, monkeypatch, supabase_env):
    calls = install_fake_httpx(
        monkeypatch,
        response=FakeResponse(status_code=200, content=b'{"access_token": "abc"}'),
    )

    resp = await client.post(
        "/api/auth/token?grant_type=password",
        json={"email": "user@example.com", "password": "secret"},
    )

    assert resp.status_code == 200
    assert resp.json() == {"access_token": "abc"}
    assert len(calls) == 1
    call = calls[0]
    assert call["method"] == "POST"
    assert call["url"] == "https://project.supabase.co/auth/v1/token"
    assert call["params"] == {"grant_type": "password"}
    assert call["json"] == {"email": "user@example.com", "password": "secret"}
    assert call["headers"]["apikey"] == "test-anon-key"


@pytest.mark.asyncio
async def test_user_proxy_forwards_authorization_header(client, monkeypatch, supabase_env):
    calls = install_fake_httpx(
        monkeypatch,
        response=FakeResponse(status_code=200, content=b'{"id": "user-1"}'),
    )

    resp = await client.get(
        "/api/auth/user",
        headers={"Authorization": "Bearer test-jwt"},
    )

    assert resp.status_code == 200
    assert resp.json() == {"id": "user-1"}
    call = calls[0]
    assert call["method"] == "GET"
    assert call["url"] == "https://project.supabase.co/auth/v1/user"
    assert call["headers"]["Authorization"] == "Bearer test-jwt"


@pytest.mark.asyncio
async def test_proxy_returns_503_when_supabase_is_not_configured(client, monkeypatch):
    for name in (
        "SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "VITE_SUPABASE_URL",
        "VITE_SUPABASE_ANON_KEY",
    ):
        monkeypatch.delenv(name, raising=False)

    resp = await client.post("/api/auth/signup", json={"email": "user@example.com"})

    assert resp.status_code == 503
    assert "not configured" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_proxy_returns_503_on_upstream_transport_error(
    client, monkeypatch, supabase_env
):
    install_fake_httpx(monkeypatch, error=httpx.ConnectError("boom"))

    resp = await client.post("/api/auth/otp", json={"email": "user@example.com"})

    assert resp.status_code == 503
    assert "unavailable" in resp.json()["detail"]
