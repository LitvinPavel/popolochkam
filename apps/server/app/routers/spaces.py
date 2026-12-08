"""Shared Spaces & Invites router (/api/v1/spaces)."""

from datetime import datetime, timedelta, timezone
import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import AuthUser, get_current_user
from ..deps import get_db
from ..models import Note, NoteActivity, Space, SpaceInvite, SpaceMember, User
from ..schemas import (
    SpaceCreate,
    SpaceInviteCreate,
    SpaceInviteRead,
    SpaceMemberRead,
    SpaceNotificationRead,
    SpaceRead,
    SpaceUpdate,
)
from ..services.spaces_service import (
    format_user_label,
    get_user_space_ids,
    require_space_membership,
    resolve_user_labels,
)

router = APIRouter()


def _require_user_id(current_user: AuthUser) -> str:
    if not current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Shared spaces require an authenticated user account",
        )
    return current_user.user_id


async def _build_space_read(
    db: AsyncSession,
    space: Space,
    role: str,
) -> SpaceRead:
    count = (
        await db.execute(
            select(func.count(SpaceMember.id)).where(SpaceMember.space_id == space.id)
        )
    ).scalar_one()
    return SpaceRead(
        id=space.id,
        name=space.name,
        owner_id=space.owner_id,
        ai_routing_hint=space.ai_routing_hint or "",
        role=role,
        member_count=int(count or 1),
        created_at=space.created_at,
    )


@router.get("", response_model=list[SpaceRead])
@router.get("/", response_model=list[SpaceRead], include_in_schema=False)
async def list_spaces(
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    if not current_user.user_id:
        return []

    rows = (
        await db.execute(
            select(Space, SpaceMember.role)
            .join(SpaceMember, SpaceMember.space_id == Space.id)
            .where(SpaceMember.user_id == current_user.user_id)
            .order_by(Space.created_at.asc())
        )
    ).all()
    if not rows:
        return []

    space_ids = [space.id for space, _ in rows]
    counts_rows = (
        await db.execute(
            select(SpaceMember.space_id, func.count(SpaceMember.id))
            .where(SpaceMember.space_id.in_(space_ids))
            .group_by(SpaceMember.space_id)
        )
    ).all()
    counts = {sid: int(cnt) for sid, cnt in counts_rows}

    return [
        SpaceRead(
            id=space.id,
            name=space.name,
            owner_id=space.owner_id,
            ai_routing_hint=space.ai_routing_hint or "",
            role=role,
            member_count=counts.get(space.id, 1),
            created_at=space.created_at,
        )
        for space, role in rows
    ]


@router.get("/notifications", response_model=list[SpaceNotificationRead])
async def list_space_notifications(
    limit: int = Query(30, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    if not current_user.user_id:
        return []

    space_ids = await get_user_space_ids(db, current_user.user_id)
    if not space_ids:
        return []

    stmt = (
        select(NoteActivity, Note.title, Note.space_id, Space.name)
        .join(Note, Note.id == NoteActivity.note_id)
        .join(Space, Space.id == Note.space_id)
        .where(Note.space_id.in_(space_ids))
        .where(
            (NoteActivity.user_id.is_(None))
            | (NoteActivity.user_id != current_user.user_id)
        )
        .order_by(NoteActivity.created_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        return []

    labels = await resolve_user_labels(db, [act.user_id for act, _, _, _ in rows])
    return [
        SpaceNotificationRead(
            id=act.id,
            note_id=act.note_id,
            note_title=note_title or "Заметка",
            space_id=space_id,
            space_name=space_name or "Общее пространство",
            user_id=act.user_id,
            user_label=labels.get(act.user_id or "", format_user_label(None, act.user_id)),
            action=act.action,
            details=act.details or "",
            created_at=act.created_at,
        )
        for act, note_title, space_id, space_name in rows
    ]


@router.post("", response_model=SpaceRead, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=SpaceRead, status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def create_space(
    payload: SpaceCreate,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    user_id = _require_user_id(current_user)
    space = Space(
        name=payload.name.strip(),
        owner_id=user_id,
        ai_routing_hint=payload.ai_routing_hint.strip(),
    )
    db.add(space)
    await db.flush()

    member = SpaceMember(
        space_id=space.id,
        user_id=user_id,
        role="owner",
    )
    db.add(member)
    await db.commit()
    await db.refresh(space)
    return await _build_space_read(db, space, "owner")


@router.patch("/{space_id}", response_model=SpaceRead)
async def update_space(
    space_id: UUID,
    payload: SpaceUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    user_id = _require_user_id(current_user)
    space, member = await require_space_membership(db, space_id, user_id, require_owner=True)

    if payload.name is not None:
        space.name = payload.name.strip()
    if payload.ai_routing_hint is not None:
        space.ai_routing_hint = payload.ai_routing_hint.strip()

    await db.commit()
    await db.refresh(space)
    return await _build_space_read(db, space, member.role)


@router.delete("/{space_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_space(
    space_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    user_id = _require_user_id(current_user)
    space, _ = await require_space_membership(db, space_id, user_id, require_owner=True)
    await db.delete(space)
    await db.commit()


@router.get("/{space_id}/members", response_model=list[SpaceMemberRead])
async def list_space_members(
    space_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    user_id = _require_user_id(current_user)
    await require_space_membership(db, space_id, user_id)

    members = (
        await db.execute(
            select(SpaceMember)
            .where(SpaceMember.space_id == space_id)
            .order_by(SpaceMember.joined_at.asc())
        )
    ).scalars().all()

    user_uuids: list[UUID] = []
    for m in members:
        try:
            user_uuids.append(UUID(m.user_id))
        except ValueError:
            pass
    emails_by_id: dict[str, str] = {}
    if user_uuids:
        rows = (
            await db.execute(select(User.id, User.email).where(User.id.in_(set(user_uuids))))
        ).all()
        emails_by_id = {str(uid): email for uid, email in rows}

    return [
        SpaceMemberRead(
            user_id=m.user_id,
            label=format_user_label(emails_by_id.get(m.user_id), m.user_id),
            email=emails_by_id.get(m.user_id),
            role=m.role,
            joined_at=m.joined_at,
        )
        for m in members
    ]


@router.delete("/{space_id}/members/{member_user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_space_member(
    space_id: UUID,
    member_user_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    user_id = _require_user_id(current_user)
    _, actor = await require_space_membership(db, space_id, user_id)

    if member_user_id != user_id and actor.role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only owner can remove other members",
        )

    target = (
        await db.execute(
            select(SpaceMember).where(
                SpaceMember.space_id == space_id,
                SpaceMember.user_id == member_user_id,
            )
        )
    ).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
    if target.role == "owner":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Owner cannot leave the space; delete the space instead",
        )

    await db.delete(target)
    await db.commit()


@router.post("/{space_id}/invites", response_model=SpaceInviteRead, status_code=status.HTTP_201_CREATED)
async def create_space_invite(
    space_id: UUID,
    payload: SpaceInviteCreate,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    user_id = _require_user_id(current_user)
    space, _ = await require_space_membership(db, space_id, user_id, require_owner=True)

    token = secrets.token_urlsafe(24)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=payload.expires_in_hours)
    invited_email = payload.invited_email.strip().lower() if payload.invited_email else None

    invite = SpaceInvite(
        space_id=space.id,
        token=token,
        invited_email=invited_email or None,
        created_by=user_id,
        expires_at=expires_at,
    )
    db.add(invite)
    await db.commit()
    await db.refresh(invite)

    labels = await resolve_user_labels(db, [user_id])
    return SpaceInviteRead(
        id=invite.id,
        space_id=space.id,
        space_name=space.name,
        token=invite.token,
        invite_path=f"/invite/{invite.token}",
        invited_email=invite.invited_email,
        created_by=invite.created_by,
        created_by_label=labels.get(user_id, format_user_label(None, user_id)),
        expires_at=invite.expires_at,
        used_at=invite.used_at,
        already_member=True,
    )


async def _load_valid_invite(
    db: AsyncSession,
    token: str,
) -> tuple[SpaceInvite, Space]:
    invite = (
        await db.execute(select(SpaceInvite).where(SpaceInvite.token == token))
    ).scalar_one_or_none()
    if not invite:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite not found")

    space = (
        await db.execute(select(Space).where(Space.id == invite.space_id))
    ).scalar_one_or_none()
    if not space:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Space no longer exists")
    return invite, space


@router.get("/invites/{token}", response_model=SpaceInviteRead)
async def get_invite_info(
    token: str,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    user_id = _require_user_id(current_user)
    invite, space = await _load_valid_invite(db, token)

    member = (
        await db.execute(
            select(SpaceMember.id).where(
                SpaceMember.space_id == space.id,
                SpaceMember.user_id == user_id,
            )
        )
    ).scalar_one_or_none()

    labels = await resolve_user_labels(db, [invite.created_by])
    return SpaceInviteRead(
        id=invite.id,
        space_id=space.id,
        space_name=space.name,
        token=invite.token,
        invite_path=f"/invite/{invite.token}",
        invited_email=invite.invited_email,
        created_by=invite.created_by,
        created_by_label=labels.get(invite.created_by, format_user_label(None, invite.created_by)),
        expires_at=invite.expires_at,
        used_at=invite.used_at,
        already_member=member is not None,
    )


@router.post("/invites/{token}/accept", response_model=SpaceRead)
async def accept_invite(
    token: str,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    user_id = _require_user_id(current_user)
    invite, space = await _load_valid_invite(db, token)

    existing_member = (
        await db.execute(
            select(SpaceMember).where(
                SpaceMember.space_id == space.id,
                SpaceMember.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if existing_member:
        return await _build_space_read(db, space, existing_member.role)

    now = datetime.now(timezone.utc)
    if invite.expires_at and invite.expires_at < now:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invite link has expired")
    if invite.used_at is not None:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invite link has already been used")

    if invite.invited_email:
        try:
            user_email = (
                await db.execute(select(User.email).where(User.id == UUID(user_id)))
            ).scalar_one_or_none()
        except ValueError:
            user_email = None
        if not user_email or user_email.strip().lower() != invite.invited_email.strip().lower():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This invite is issued for a different email address",
            )

    member = SpaceMember(
        space_id=space.id,
        user_id=user_id,
        role="member",
    )
    db.add(member)
    invite.used_at = now
    await db.commit()
    return await _build_space_read(db, space, "member")
