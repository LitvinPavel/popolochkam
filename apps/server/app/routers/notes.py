"""Notes router for PoPoLochkam backend.

Provides CRUD endpoints and idempotent creation for audio and text notes.
All routes are scoped to the authenticated user when Supabase Auth is active.
"""

from datetime import datetime, timezone
import mimetypes
import os
from uuid import UUID

import aiofiles
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import AuthUser, get_current_user
from ..deps import get_db
from ..models import Note, NoteStatus
from ..schemas import NoteCreateText, NoteRead, NoteReprocessRequest, NoteUpdate
from ..worker import process_note

router = APIRouter()

IS_SERVERLESS = bool(os.getenv("VERCEL") or os.getenv("AI_SYNC_PROCESS"))

DEFAULT_MEDIA_DIR = "/tmp/media" if os.getenv("VERCEL") else "/app/media"
MEDIA_DIR = os.getenv("MEDIA_DIR", DEFAULT_MEDIA_DIR)
try:
    os.makedirs(MEDIA_DIR, exist_ok=True)
except OSError:
    MEDIA_DIR = "/tmp/media"
    os.makedirs(MEDIA_DIR, exist_ok=True)


def _parse_recorded_at(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    normalized = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid recorded_at ISO timestamp") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _user_scoped_note_stmt(note_id: UUID, current_user: AuthUser):
    stmt = select(Note).where(Note.id == note_id)
    if current_user.user_id:
        stmt = stmt.where(Note.user_id == current_user.user_id)
    return stmt


def note_to_schema(note: Note) -> NoteRead:
    audio_url = f"/api/v1/notes/{note.id}/audio" if note.audio_path else None
    prompts = note.ai_questions or []
    return NoteRead(
        id=note.id,
        client_id=note.client_id,
        source=note.source or "app",
        recorded_at=note.recorded_at,
        duration_sec=note.duration_sec,
        audio_url=audio_url,
        raw_transcript=note.raw_transcript,
        title=note.title or "Новая заметка",
        summary=note.summary or "",
        action_items=note.action_items or [],
        ai_prompts=prompts,
        ai_questions=prompts,
        tags=note.tags or [],
        status=note.status,
        error_message=note.error_message,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


@router.post("/audio", response_model=NoteRead, status_code=status.HTTP_201_CREATED)
async def create_audio_note(
    file: UploadFile = File(...),
    client_id: str = Form(...),
    recorded_at: str | None = Form(None),
    duration_sec: int | None = Form(None),
    hint_tag: str | None = Form(None),
    source: str = Form("app"),
    target_note_id: str | None = Form(None),
    mode: str = Form("create"),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    parsed_target_id: UUID | None = None
    if target_note_id and target_note_id.strip():
        try:
            parsed_target_id = UUID(target_note_id.strip())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid target_note_id UUID") from exc
        target_check = await db.execute(_user_scoped_note_stmt(parsed_target_id, current_user))
        if not target_check.scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Target note not found")

    result = await db.execute(select(Note).where(Note.client_id == client_id))
    existing = result.scalar_one_or_none()
    if existing:
        if current_user.user_id and existing.user_id and existing.user_id != current_user.user_id:
            raise HTTPException(status_code=403, detail="Forbidden client_id")
        return note_to_schema(existing)

    parsed_recorded_at = _parse_recorded_at(recorded_at)
    ext = os.path.splitext(file.filename or "")[1] or ".webm"
    safe_client_id = os.path.basename(client_id)
    file_path = os.path.join(MEDIA_DIR, f"{safe_client_id}{ext}")

    content = await file.read()
    async with aiofiles.open(file_path, "wb") as out_file:
        await out_file.write(content)

    tags = [hint_tag.strip()] if hint_tag and hint_tag.strip() else []
    title = f"Голосовая заметка #{tags[0]}" if tags else "Голосовая заметка"

    note = Note(
        user_id=current_user.user_id,
        client_id=client_id,
        source=source,
        recorded_at=parsed_recorded_at,
        duration_sec=duration_sec,
        audio_path=file_path,
        title=title,
        summary="Сохранено на сервере и ожидает расшифровки.",
        tags=tags,
        status=NoteStatus.queued.value,
    )
    db.add(note)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        again = await db.execute(select(Note).where(Note.client_id == client_id))
        existing_after_race = again.scalar_one_or_none()
        if existing_after_race:
            return note_to_schema(existing_after_race)
        raise
    await db.refresh(note)
    if IS_SERVERLESS or parsed_target_id is not None or mode == "append":
        note = await process_note(
            db,
            note,
            audio_bytes=content,
            audio_mime=file.content_type,
            explicit_target_note_id=parsed_target_id,
        )
    return note_to_schema(note)


@router.post("/text", response_model=NoteRead, status_code=status.HTTP_201_CREATED)
async def create_text_note(
    payload: NoteCreateText,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    if payload.target_note_id is not None:
        target_check = await db.execute(_user_scoped_note_stmt(payload.target_note_id, current_user))
        if not target_check.scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Target note not found")

    result = await db.execute(select(Note).where(Note.client_id == payload.client_id))
    existing = result.scalar_one_or_none()
    if existing:
        if current_user.user_id and existing.user_id and existing.user_id != current_user.user_id:
            raise HTTPException(status_code=403, detail="Forbidden client_id")
        return note_to_schema(existing)

    tags = [payload.hint_tag.strip()] if payload.hint_tag and payload.hint_tag.strip() else []
    text_body = payload.text or ""
    title = text_body[:64]

    note = Note(
        user_id=current_user.user_id,
        client_id=payload.client_id,
        source=payload.source,
        recorded_at=payload.recorded_at or datetime.now(timezone.utc),
        duration_sec=None,
        raw_transcript=text_body,
        title=title,
        summary="Сохранено на сервере и ожидает структурирования.",
        tags=tags,
        status=NoteStatus.queued.value,
    )
    db.add(note)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        again = await db.execute(select(Note).where(Note.client_id == payload.client_id))
        existing_after_race = again.scalar_one_or_none()
        if existing_after_race:
            return note_to_schema(existing_after_race)
        raise
    await db.refresh(note)
    if IS_SERVERLESS or payload.target_note_id is not None or payload.mode == "append":
        note = await process_note(
            db,
            note,
            explicit_target_note_id=payload.target_note_id,
        )
    return note_to_schema(note)


@router.get("", response_model=list[NoteRead])
@router.get("/", response_model=list[NoteRead], include_in_schema=False)
async def list_notes(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    stmt = select(Note)
    if current_user.user_id:
        stmt = stmt.where(Note.user_id == current_user.user_id)
    stmt = (
        stmt.order_by(Note.recorded_at.desc(), Note.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(stmt)
    notes = result.scalars().all()
    return [note_to_schema(n) for n in notes]


@router.get("/{note_id}", response_model=NoteRead)
async def get_note(
    note_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    result = await db.execute(_user_scoped_note_stmt(note_id, current_user))
    note = result.scalar_one_or_none()
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    return note_to_schema(note)


@router.get("/{note_id}/audio")
async def get_audio(
    note_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    result = await db.execute(_user_scoped_note_stmt(note_id, current_user))
    note = result.scalar_one_or_none()
    if not note or not note.audio_path or not os.path.isfile(note.audio_path):
        raise HTTPException(status_code=404, detail="Audio not found")

    guessed_type, _ = mimetypes.guess_type(note.audio_path)
    return FileResponse(
        note.audio_path,
        media_type=guessed_type or "application/octet-stream",
        filename=os.path.basename(note.audio_path),
    )


@router.patch("/{note_id}", response_model=NoteRead)
async def update_note(
    note_id: UUID,
    payload: NoteUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    result = await db.execute(_user_scoped_note_stmt(note_id, current_user))
    note = result.scalar_one_or_none()
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")

    update_data = payload.model_dump(exclude_unset=True)
    if "ai_prompts" in update_data and "ai_questions" not in update_data:
        update_data["ai_questions"] = update_data.pop("ai_prompts")
    else:
        update_data.pop("ai_prompts", None)
    for field, value in update_data.items():
        setattr(note, field, value)
    await db.commit()
    await db.refresh(note)
    return note_to_schema(note)


@router.post("/{note_id}/reprocess", response_model=NoteRead)
async def reprocess_note(
    note_id: UUID,
    payload: NoteReprocessRequest | None = Body(None),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    result = await db.execute(_user_scoped_note_stmt(note_id, current_user))
    note = result.scalar_one_or_none()
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    if payload and payload.tags is not None:
        note.tags = [t.strip() for t in payload.tags if t.strip()]
    note.status = NoteStatus.queued.value
    note.error_message = None
    await db.commit()
    await db.refresh(note)
    if IS_SERVERLESS:
        note = await process_note(db, note, allow_merge=False)
    return note_to_schema(note)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    note_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    result = await db.execute(_user_scoped_note_stmt(note_id, current_user))
    note = result.scalar_one_or_none()
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    if note.audio_path and os.path.isfile(note.audio_path):
        os.remove(note.audio_path)
    del_stmt = delete(Note).where(Note.id == note_id)
    if current_user.user_id:
        del_stmt = del_stmt.where(Note.user_id == current_user.user_id)
    await db.execute(del_stmt)
    await db.commit()
