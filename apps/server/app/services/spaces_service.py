"""Shared Spaces access control, user label resolution, and note activity helpers."""

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
import os
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Note, NoteActivity, Space, SpaceMember, User
from ..schemas import ActionItemSchema, MergeCandidatePreview, NoteRead

AUDIO_RETENTION_DAYS = int(os.getenv("AUDIO_RETENTION_DAYS", "7"))


def _resolve_audio_availability(note: Note) -> tuple[bool, bool]:
    """Return (has_playable_audio, is_expired). Lazily deletes expired files."""
    if not note.audio_path:
        return False, False
    if not os.path.isfile(note.audio_path):
        return False, True
    if AUDIO_RETENTION_DAYS > 0:
        ref_dt = note.recorded_at or note.created_at
        if ref_dt is not None:
            if ref_dt.tzinfo is None:
                ref_dt = ref_dt.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - ref_dt > timedelta(days=AUDIO_RETENTION_DAYS):
                try:
                    os.remove(note.audio_path)
                except OSError:
                    pass
                return False, True
    return True, False


def format_user_label(email: str | None, user_id: str | None) -> str:
    if email and "@" in email:
        return email.split("@", 1)[0]
    if email:
        return email
    if user_id:
        return f"user-{user_id[:6]}"
    return "Система"


async def resolve_user_labels(
    db: AsyncSession,
    user_ids: Iterable[str | None],
) -> dict[str, str]:
    uuids: list[UUID] = []
    raw_by_uuid: dict[UUID, str] = {}
    for raw in user_ids:
        if not raw:
            continue
        cleaned = str(raw).strip()
        if not cleaned:
            continue
        try:
            parsed = UUID(cleaned)
        except ValueError:
            continue
        uuids.append(parsed)
        raw_by_uuid[parsed] = cleaned

    labels: dict[str, str] = {}
    if not uuids:
        return labels

    rows = (
        await db.execute(select(User.id, User.email).where(User.id.in_(set(uuids))))
    ).all()
    for uid, email in rows:
        raw_key = raw_by_uuid.get(uid, str(uid))
        labels[raw_key] = format_user_label(email, raw_key)
        labels[str(uid)] = labels[raw_key]
    return labels


async def get_user_space_ids(db: AsyncSession, user_id: str | None) -> list[UUID]:
    if not user_id:
        return []
    rows = (
        await db.execute(select(SpaceMember.space_id).where(SpaceMember.user_id == user_id))
    ).scalars().all()
    return list(rows)


async def require_space_membership(
    db: AsyncSession,
    space_id: UUID,
    user_id: str | None,
    *,
    require_owner: bool = False,
) -> tuple[Space, SpaceMember]:
    space = (await db.execute(select(Space).where(Space.id == space_id))).scalar_one_or_none()
    if not space:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Space not found")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User session required")

    member = (
        await db.execute(
            select(SpaceMember).where(
                SpaceMember.space_id == space_id,
                SpaceMember.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this space")
    if require_owner and member.role != "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Owner permission required")
    return space, member


async def get_accessible_note(
    db: AsyncSession,
    note_id: UUID,
    user_id: str | None,
    *,
    for_update: bool = False,
) -> Note:
    stmt = select(Note).where(Note.id == note_id)
    if for_update:
        stmt = stmt.with_for_update()
    note = (await db.execute(stmt)).scalar_one_or_none()
    if not note:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")

    if note.space_id is not None:
        if not user_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User session required")
        member = (
            await db.execute(
                select(SpaceMember.id).where(
                    SpaceMember.space_id == note.space_id,
                    SpaceMember.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if not member:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
        return note

    owner_id = note.created_by or note.user_id
    if user_id and owner_id and owner_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
    if user_id and not owner_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
    return note


def record_note_activity(
    db: AsyncSession,
    note_id: UUID,
    user_id: str | None,
    action: str,
    details: str = "",
) -> NoteActivity:
    entry = NoteActivity(
        note_id=note_id,
        user_id=user_id,
        action=action,
        details=details[:500],
    )
    db.add(entry)
    return entry


def _collect_note_user_ids(notes: Iterable[Note]) -> set[str]:
    ids: set[str] = set()
    for note in notes:
        for uid in (note.created_by, note.user_id, note.updated_by):
            if uid:
                ids.add(uid)
        for item in note.action_items or []:
            if isinstance(item, dict):
                for key in ("created_by", "completed_by"):
                    val = item.get(key)
                    if isinstance(val, str) and val:
                        ids.add(val)
    return ids


async def enrich_notes_to_schemas(db: AsyncSession, notes: list[Note]) -> list[NoteRead]:
    if not notes:
        return []

    space_ids = {n.space_id for n in notes if n.space_id is not None}
    space_names: dict[UUID, str] = {}
    if space_ids:
        rows = (
            await db.execute(select(Space.id, Space.name).where(Space.id.in_(space_ids)))
        ).all()
        space_names = {sid: name for sid, name in rows}

    labels = await resolve_user_labels(db, _collect_note_user_ids(notes))

    candidate_ids = {
        n.merge_candidate_note_id
        for n in notes
        if getattr(n, "merge_candidate_note_id", None) is not None
    }
    candidates_by_id: dict[UUID, Note] = {}
    if candidate_ids:
        cand_rows = (
            await db.execute(select(Note).where(Note.id.in_(candidate_ids)))
        ).scalars().all()
        candidates_by_id = {c.id: c for c in cand_rows}

    schemas: list[NoteRead] = []
    for note in notes:
        created_by = note.created_by or note.user_id
        updated_by = note.updated_by or created_by

        enriched_actions: list[ActionItemSchema] = []
        for raw in note.action_items or []:
            if not isinstance(raw, dict):
                continue
            item_created_by = raw.get("created_by")
            item_completed_by = raw.get("completed_by")
            enriched_actions.append(
                ActionItemSchema(
                    id=str(raw.get("id") or ""),
                    text=str(raw.get("text") or ""),
                    done=bool(raw.get("done", False)),
                    created_by=item_created_by,
                    created_by_label=(
                        raw.get("created_by_label")
                        or (labels.get(item_created_by) if item_created_by else None)
                    ),
                    completed_by=item_completed_by,
                    completed_by_label=(
                        raw.get("completed_by_label")
                        or (labels.get(item_completed_by) if item_completed_by else None)
                    ),
                    updated_at=raw.get("updated_at"),
                )
            )

        raw_kind = str(getattr(note, "kind", None) or "").strip().lower()
        if raw_kind not in {"task", "idea", "event", "note"}:
            if note.due_at is not None:
                resolved_kind = "event"
            elif enriched_actions:
                resolved_kind = "task"
            elif any(str(t).strip().lower() == "идея" for t in (note.tags or [])):
                resolved_kind = "idea"
            else:
                resolved_kind = "note"
        else:
            resolved_kind = raw_kind

        has_audio, audio_expired = _resolve_audio_availability(note)
        audio_url = f"/api/v1/notes/{note.id}/audio" if has_audio else None
        schemas.append(
            NoteRead(
                id=note.id,
                client_id=note.client_id,
                source=note.source or "app",
                recorded_at=note.recorded_at,
                duration_sec=note.duration_sec,
                audio_url=audio_url,
                audio_expired=audio_expired,
                raw_transcript=note.raw_transcript,
                title=note.title or "Новая заметка",
                summary=note.summary or "",
                action_items=enriched_actions,
                ai_questions=note.ai_questions or [],
                tags=note.tags or [],
                kind=resolved_kind,
                merge_candidate_note_id=(
                    note.merge_candidate_note_id
                    if note.merge_candidate_note_id in candidates_by_id
                    else None
                ),
                merge_candidate=(
                    MergeCandidatePreview(
                        id=candidates_by_id[note.merge_candidate_note_id].id,
                        title=candidates_by_id[note.merge_candidate_note_id].title or "Заметка",
                        summary=candidates_by_id[note.merge_candidate_note_id].summary or "",
                        recorded_at=candidates_by_id[note.merge_candidate_note_id].recorded_at,
                        tags=candidates_by_id[note.merge_candidate_note_id].tags or [],
                        action_items=[
                            ActionItemSchema(
                                id=str(a.get("id") or ""),
                                text=str(a.get("text") or ""),
                                done=bool(a.get("done", False)),
                            )
                            for a in (candidates_by_id[note.merge_candidate_note_id].action_items or [])
                            if isinstance(a, dict)
                        ],
                        raw_transcript=candidates_by_id[note.merge_candidate_note_id].raw_transcript,
                    )
                    if note.merge_candidate_note_id in candidates_by_id
                    else None
                ),
                status=note.status,
                due_at=note.due_at,
                space_id=note.space_id,
                space_name=space_names.get(note.space_id) if note.space_id else None,
                created_by=created_by,
                created_by_label=labels.get(created_by) if created_by else None,
                updated_by=updated_by,
                updated_by_label=labels.get(updated_by) if updated_by else None,
                error_message=note.error_message,
                created_at=note.created_at,
                updated_at=note.updated_at,
            )
        )
    return schemas
