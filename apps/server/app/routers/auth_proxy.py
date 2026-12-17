"""Local PostgreSQL authentication router (/api/auth/*).

Replaces external Supabase Auth so the app works autonomously on Layero
from Russia without VPN. Preserves the same JSON session contract.
"""

import os
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import (
    ACCESS_TOKEN_TTL_SEC,
    REFRESH_TOKEN_TTL_SEC,
    AuthUser,
    create_jwt_token,
    decode_jwt_token,
    get_current_user,
    hash_password,
    resolve_user_role,
    security,
    verify_password,
)
from ..deps import ensure_schema_initialized, get_db
from ..models import (
    BrainCategory,
    BrainMemoryFile,
    BrainThread,
    Note,
    NoteActivity,
    Space,
    SpaceMember,
    User,
    UserContextItem,
    UserProfile,
)
from ..services.rate_limit import SlidingWindowRateLimiter

router = APIRouter()

auth_rate_limiter = SlidingWindowRateLimiter(max_requests=15, window_seconds=60)


def _extract_client_ip(request: Request) -> str:
    forwarded = (request.headers.get("x-forwarded-for") or "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip() or "unknown"
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class AuthCredentials(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=6, max_length=256)


def _build_session_payload(user: User) -> dict:
    user_id = str(user.id)
    token_version = int(user.token_version or 1)
    effective_role = resolve_user_role(user.email, getattr(user, "role", None))
    access_token, expires_at = create_jwt_token(
        user_id,
        user.email,
        role=effective_role,
        token_type="access",
        ttl_sec=ACCESS_TOKEN_TTL_SEC,
        token_version=token_version,
    )
    refresh_token, _ = create_jwt_token(
        user_id,
        user.email,
        role=effective_role,
        token_type="refresh",
        ttl_sec=REFRESH_TOKEN_TTL_SEC,
        token_version=token_version,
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
            "role": effective_role,
        },
    }


@router.post("/signup")
async def signup(
    payload: AuthCredentials,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    if not auth_rate_limiter.allow(_extract_client_ip(request)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много попыток. Попробуйте через минуту.",
        )
    await ensure_schema_initialized()
    email = payload.email.strip().lower()
    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Пользователь с таким email уже зарегистрирован",
        )

    user = User(email=email, password_hash=hash_password(payload.password), token_version=1, role="user")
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
    if not auth_rate_limiter.allow(_extract_client_ip(request)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много попыток входа. Попробуйте через минуту.",
        )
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
        try:
            user_uuid = UUID(user_id)
        except ValueError as exc:
            raise HTTPException(status_code=401, detail="Invalid user ID in token") from exc
        result = await db.execute(select(User).where(User.id == user_uuid))
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        if int(decoded.get("ver") or 1) != int(user.token_version or 1):
            raise HTTPException(status_code=401, detail="Refresh token has been revoked")
        return _build_session_payload(user)

    raise HTTPException(status_code=400, detail=f"Unsupported grant_type: {grant_type}")


@router.post("/logout")
async def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_db),
):
    if credentials and credentials.credentials:
        try:
            payload = decode_jwt_token(credentials.credentials.strip(), expected_type="access")
            user_id = str(payload.get("sub") or "").strip()
            if user_id:
                user_uuid = UUID(user_id)
                user = (await db.execute(select(User).where(User.id == user_uuid))).scalar_one_or_none()
                if user:
                    user.token_version = int(user.token_version or 1) + 1
                    await db.commit()
        except Exception:
            pass
    return {"status": "ok"}


@router.get("/user")
async def get_me(current_user: AuthUser = Depends(get_current_user)):
    return {
        "id": current_user.user_id,
        "email": current_user.email,
        "role": current_user.role,
    }


@router.delete("/account", status_code=status.HTTP_200_OK)
async def delete_account(
    current_user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Permanently delete user account, notes, audio files, profile, and owned spaces."""
    if current_user.is_legacy_token or not current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User session required",
        )

    uid = current_user.user_id
    try:
        user_uuid = UUID(uid)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid user ID") from exc

    owned_space_ids = list(
        (await db.execute(select(Space.id).where(Space.owner_id == uid))).scalars().all()
    )

    personal_notes_filter = (Note.space_id.is_(None)) & (
        or_(Note.created_by == uid, Note.user_id == uid)
    )
    notes_to_delete_stmt = select(Note).where(
        or_(
            personal_notes_filter,
            Note.space_id.in_(owned_space_ids) if owned_space_ids else False,
        )
    )
    notes_to_delete = list((await db.execute(notes_to_delete_stmt)).scalars().all())
    for note in notes_to_delete:
        if note.audio_path and os.path.isfile(note.audio_path):
            try:
                os.remove(note.audio_path)
            except OSError:
                pass

    await db.execute(delete(Note).where(personal_notes_filter))
    if owned_space_ids:
        await db.execute(delete(Space).where(Space.id.in_(owned_space_ids)))
    await db.execute(delete(SpaceMember).where(SpaceMember.user_id == uid))
    await db.execute(delete(NoteActivity).where(NoteActivity.user_id == uid))
    await db.execute(delete(BrainThread).where(BrainThread.user_id == uid))
    await db.execute(delete(BrainCategory).where(BrainCategory.user_id == uid))
    await db.execute(delete(BrainMemoryFile).where(BrainMemoryFile.user_id == uid))
    await db.execute(
        delete(UserContextItem)
        .where(UserContextItem.space_id.is_(None))
        .where(UserContextItem.user_id == uid)
    )
    await db.execute(delete(UserProfile).where(UserProfile.user_id == uid))
    await db.execute(delete(User).where(User.id == user_uuid))
    await db.commit()
    return {"status": "deleted"}
