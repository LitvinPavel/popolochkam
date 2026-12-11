"""User profile, AI personalization, integrations & dynamic personal context router."""

import os
import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import AuthUser, get_current_user
from ..deps import get_db
from ..models import UserContextItem, UserProfile
from ..schemas import (
    ProfileRead,
    ProfileUpdate,
    TelegramIntegrationStatus,
    UserContextClearResponse,
    UserContextItemRead,
)

router = APIRouter()


def _resolve_profile_key(current_user: AuthUser) -> str:
    return current_user.user_id or "default"


@router.get("", response_model=ProfileRead)
@router.get("/", response_model=ProfileRead, include_in_schema=False)
async def get_profile(
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    profile_key = _resolve_profile_key(current_user)
    result = await db.execute(select(UserProfile).where(UserProfile.user_id == profile_key))
    profile = result.scalar_one_or_none()
    if not profile:
        return ProfileRead(ai_instructions="", ai_instructions_enabled=True)
    return ProfileRead(
        ai_instructions=profile.ai_instructions or "",
        ai_instructions_enabled=bool(profile.ai_instructions_enabled),
    )


@router.put("", response_model=ProfileRead)
@router.put("/", response_model=ProfileRead, include_in_schema=False)
async def update_profile(
    payload: ProfileUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    profile_key = _resolve_profile_key(current_user)
    result = await db.execute(select(UserProfile).where(UserProfile.user_id == profile_key))
    profile = result.scalar_one_or_none()

    cleaned_instructions = payload.ai_instructions.strip()
    if not profile:
        profile = UserProfile(
            user_id=profile_key,
            ai_instructions=cleaned_instructions,
            ai_instructions_enabled=payload.ai_instructions_enabled,
        )
        db.add(profile)
    else:
        profile.ai_instructions = cleaned_instructions
        profile.ai_instructions_enabled = payload.ai_instructions_enabled

    await db.commit()
    await db.refresh(profile)
    return ProfileRead(
        ai_instructions=profile.ai_instructions or "",
        ai_instructions_enabled=bool(profile.ai_instructions_enabled),
    )


@router.get("/context", response_model=list[UserContextItemRead])
async def list_user_context(
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    """Return accumulated personal context strictly isolated to the current user."""
    profile_key = _resolve_profile_key(current_user)
    rows = (
        await db.execute(
            select(UserContextItem)
            .where(UserContextItem.space_id.is_(None))
            .where(UserContextItem.user_id == profile_key)
            .order_by(UserContextItem.updated_at.desc())
        )
    ).scalars().all()
    return [UserContextItemRead.model_validate(row) for row in rows]


@router.delete("/context/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user_context_item(
    item_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    """Delete a single personal context item owned by the current user."""
    profile_key = _resolve_profile_key(current_user)
    row = (
        await db.execute(
            select(UserContextItem)
            .where(UserContextItem.id == item_id)
            .where(UserContextItem.space_id.is_(None))
            .where(UserContextItem.user_id == profile_key)
        )
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Context item not found")
    await db.delete(row)
    await db.commit()


@router.delete("/context", response_model=UserContextClearResponse)
async def clear_user_context(
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    """Clear all accumulated personal context items for the current user."""
    profile_key = _resolve_profile_key(current_user)
    result = await db.execute(
        delete(UserContextItem)
        .where(UserContextItem.space_id.is_(None))
        .where(UserContextItem.user_id == profile_key)
    )
    await db.commit()
    return UserContextClearResponse(deleted_count=int(result.rowcount or 0))


def _mask_chat_id(chat_id: str | None) -> str | None:
    if not chat_id:
        return None
    if len(chat_id) <= 4:
        return "***"
    return f"***{chat_id[-4:]}"


@router.get("/integrations/telegram", response_model=TelegramIntegrationStatus)
async def get_telegram_integration(
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    profile_key = _resolve_profile_key(current_user)
    profile = (
        await db.execute(select(UserProfile).where(UserProfile.user_id == profile_key))
    ).scalar_one_or_none()
    bot_username = os.getenv("TELEGRAM_BOT_USERNAME", "").strip() or None
    if not profile:
        return TelegramIntegrationStatus(connected=False, bot_username=bot_username)
    return TelegramIntegrationStatus(
        connected=bool(profile.telegram_chat_id),
        chat_id_masked=_mask_chat_id(profile.telegram_chat_id),
        link_token=profile.telegram_link_token,
        bot_username=bot_username,
    )


@router.post("/integrations/telegram/link", response_model=TelegramIntegrationStatus)
async def generate_telegram_link_token(
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    profile_key = _resolve_profile_key(current_user)
    profile = (
        await db.execute(select(UserProfile).where(UserProfile.user_id == profile_key))
    ).scalar_one_or_none()
    token = f"tg_{secrets.token_urlsafe(12)}"
    if not profile:
        profile = UserProfile(
            user_id=profile_key,
            ai_instructions="",
            ai_instructions_enabled=True,
            telegram_link_token=token,
        )
        db.add(profile)
    else:
        profile.telegram_link_token = token
    await db.commit()
    await db.refresh(profile)
    return TelegramIntegrationStatus(
        connected=bool(profile.telegram_chat_id),
        chat_id_masked=_mask_chat_id(profile.telegram_chat_id),
        link_token=profile.telegram_link_token,
        bot_username=os.getenv("TELEGRAM_BOT_USERNAME", "").strip() or None,
    )


@router.delete("/integrations/telegram", status_code=status.HTTP_204_NO_CONTENT)
async def unlink_telegram_integration(
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    profile_key = _resolve_profile_key(current_user)
    profile = (
        await db.execute(select(UserProfile).where(UserProfile.user_id == profile_key))
    ).scalar_one_or_none()
    if profile:
        profile.telegram_chat_id = None
        profile.telegram_link_token = None
        await db.commit()
