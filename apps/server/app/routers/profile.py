"""User profile & AI personalization router."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import AuthUser, get_current_user
from ..deps import get_db
from ..models import UserProfile
from ..schemas import ProfileRead, ProfileUpdate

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
