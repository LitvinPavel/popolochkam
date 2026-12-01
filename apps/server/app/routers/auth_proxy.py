"""Same-origin Supabase Auth proxy router (/api/auth/*).

Allows the PWA to authenticate and refresh tokens via the Vercel/FastAPI domain
without direct browser requests to *.supabase.co (which may be throttled/blocked).
"""

import os
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
import httpx

router = APIRouter()


def _get_supabase_config() -> tuple[str, str]:
    url = (os.getenv("SUPABASE_URL") or os.getenv("VITE_SUPABASE_URL") or "").strip().rstrip("/")
    anon_key = (
        os.getenv("SUPABASE_ANON_KEY") or os.getenv("VITE_SUPABASE_ANON_KEY") or ""
    ).strip()
    if not url or not anon_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Auth is not configured on the server",
        )
    return url, anon_key


async def _forward_to_supabase(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: Any = None,
    auth_header: str | None = None,
) -> Response:
    supabase_url, anon_key = _get_supabase_config()
    headers = {
        "apikey": anon_key,
        "Content-Type": "application/json",
    }
    if auth_header:
        headers["Authorization"] = auth_header

    try:
        async with httpx.AsyncClient(timeout=8.5) as client:
            upstream = await client.request(
                method,
                f"{supabase_url}/auth/v1{path}",
                params=params,
                json=json_body,
                headers=headers,
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Auth service temporarily unavailable",
        ) from exc

    media_type = upstream.headers.get("content-type", "application/json")
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        media_type=media_type,
    )


@router.post("/token")
async def proxy_token(
    request: Request,
    grant_type: str = Query(...),
):
    body = await request.json()
    return await _forward_to_supabase(
        "POST",
        "/token",
        params={"grant_type": grant_type},
        json_body=body,
    )


@router.post("/signup")
async def proxy_signup(request: Request):
    body = await request.json()
    return await _forward_to_supabase("POST", "/signup", json_body=body)


@router.post("/otp")
async def proxy_otp(request: Request):
    body = await request.json()
    return await _forward_to_supabase("POST", "/otp", json_body=body)


@router.post("/logout")
async def proxy_logout(request: Request):
    auth_header = request.headers.get("Authorization")
    return await _forward_to_supabase("POST", "/logout", auth_header=auth_header)


@router.get("/user")
async def proxy_user(request: Request):
    auth_header = request.headers.get("Authorization")
    return await _forward_to_supabase("GET", "/user", auth_header=auth_header)
