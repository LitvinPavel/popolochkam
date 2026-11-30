"""Authentication helpers for PoPoLochkam backend.

Supports Supabase Auth JWT verification (via Supabase /auth/v1/user with short TTL cache)
and static Bearer API_TOKEN / API_SECRET_KEY fallback for Shortcuts / local dev.
"""

from dataclasses import dataclass
import hashlib
import os
import time

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import httpx

security = HTTPBearer(auto_error=False)

_TOKEN_CACHE_TTL_SEC = 60.0
_token_cache: dict[str, tuple[str, float]] = {}


@dataclass(frozen=True)
class AuthUser:
    user_id: str | None
    is_legacy_token: bool = False


def _get_static_api_token() -> str:
    return (os.getenv("API_TOKEN") or os.getenv("API_SECRET_KEY") or "TEST_TOKEN").strip()


def _get_supabase_config() -> tuple[str, str]:
    url = (os.getenv("SUPABASE_URL") or os.getenv("VITE_SUPABASE_URL") or "").strip().rstrip("/")
    anon_key = (
        os.getenv("SUPABASE_ANON_KEY") or os.getenv("VITE_SUPABASE_ANON_KEY") or ""
    ).strip()
    return url, anon_key


async def _verify_supabase_token(token: str, supabase_url: str, anon_key: str) -> str:
    cache_key = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.monotonic()
    cached = _token_cache.get(cache_key)
    if cached and cached[1] > now:
        return cached[0]

    headers = {"Authorization": f"Bearer {token}"}
    if anon_key:
        headers["apikey"] = anon_key

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{supabase_url}/auth/v1/user", headers=headers)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Auth service unavailable",
        ) from exc

    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired auth session",
        )

    data = resp.json()
    user_id = str(data.get("id") or "").strip()
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Supabase user ID missing in token",
        )

    _token_cache[cache_key] = (user_id, now + _TOKEN_CACHE_TTL_SEC)
    return user_id


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> AuthUser:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization token",
        )

    token = credentials.credentials.strip()
    static_token = _get_static_api_token()
    if static_token and token == static_token:
        owner_id = (os.getenv("DEFAULT_USER_ID") or "").strip() or None
        return AuthUser(user_id=owner_id, is_legacy_token=True)

    supabase_url, anon_key = _get_supabase_config()
    if supabase_url:
        user_id = await _verify_supabase_token(token, supabase_url, anon_key)
        return AuthUser(user_id=user_id, is_legacy_token=False)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing API token",
    )
