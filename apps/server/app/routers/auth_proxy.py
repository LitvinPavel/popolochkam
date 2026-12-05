"""Local PostgreSQL authentication router (/api/auth/*).

Replaces external Supabase Auth so the app works autonomously on Layero
from Russia without VPN. Preserves the same JSON session contract.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import (
    ACCESS_TOKEN_TTL_SEC,
    REFRESH_TOKEN_TTL_SEC,
    AuthUser,
    create_jwt_token,
    decode_jwt_token,
    get_current_user,
    hash_password,
    verify_password,
)
from ..deps import ensure_schema_initialized, get_db
from ..models import User

router = APIRouter()


class AuthCredentials(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=6, max_length=256)


def _build_session_payload(user: User) -> dict:
    user_id = str(user.id)
    access_token, expires_at = create_jwt_token(
        user_id, user.email, token_type="access", ttl_sec=ACCESS_TOKEN_TTL_SEC
    )
    refresh_token, _ = create_jwt_token(
        user_id, user.email, token_type="refresh", ttl_sec=REFRESH_TOKEN_TTL_SEC
    )
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_in": ACCESS_TOKEN_TTL_SEC,
        "expires_at": expires_at,
        "token_type": "bearer",
        "user": {
            "id": user_id,
            "email": user.email,
        },
    }


@router.post("/signup")
async def signup(payload: AuthCredentials, db: AsyncSession = Depends(get_db)):
    await ensure_schema_initialized()
    email = payload.email.strip().lower()
    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Пользователь с таким email уже зарегистрирован",
        )

    user = User(email=email, password_hash=hash_password(payload.password))
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return _build_session_payload(user)


@router.post("/token")
async def token(
    request: Request,
    grant_type: str = Query("password"),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    body = await request.json()

    if grant_type == "password":
        email = str(body.get("email") or "").strip().lower()
        password = str(body.get("password") or "")
        if not email or not password:
            raise HTTPException(status_code=400, detail="Введите email и пароль")
        result = await db.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        if not user or not verify_password(password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Неверный email или пароль",
            )
        return _build_session_payload(user)

    if grant_type == "refresh_token":
        refresh_tok = str(body.get("refresh_token") or "").strip()
        if not refresh_tok:
            raise HTTPException(status_code=401, detail="Missing refresh token")
        decoded = decode_jwt_token(refresh_tok, expected_type="refresh")
        user_id = str(decoded.get("sub") or "").strip()
        result = await db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        return _build_session_payload(user)

    raise HTTPException(status_code=400, detail=f"Unsupported grant_type: {grant_type}")


@router.post("/logout")
async def logout():
    return {"status": "ok"}


@router.get("/user")
async def get_me(current_user: AuthUser = Depends(get_current_user)):
    return {
        "id": current_user.user_id,
        "email": current_user.email,
    }
