"""Notes router for PoPoLochkam backend.

Provides CRUD endpoints, 2-step STT (Yandex SpeechKit) -> LLM (GigaChat-3-Ultra) processing,
Shared Spaces access control, atomic checklist item mutations, activity log, and voice/text append.
"""

from datetime import datetime, timedelta, timezone
import io
import mimetypes
import os
import re
from uuid import UUID, uuid4
import zipfile

import aiofiles
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, Response
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import AuthUser, get_current_user
from ..deps import get_db
from ..models import Note, NoteActivity, NoteStatus
from ..schemas import (
    ActionCreateRequest,
    ActionToggleRequest,
    NoteActivityRead,
    NoteCreateText,
    NoteMergeConfirmRequest,
    NoteRead,
    NoteReprocessRequest,
    NotesAskRequest,
    NotesAskResponse,
    NoteSearchHit,
    NoteSourceRef,
    NoteUpdate,
    RelatedNoteRef,
    WeeklyDigestResponse,
)
from ..services.ai_pipeline import get_ai_provider, structure_text_with_ai, transcribe_audio_with_ai
from ..services.knowledge_service import (
    ask_notes_knowledge_base,
    build_weekly_digest,
    find_related_notes,
    load_user_notes_scope,
    rank_notes_by_query,
)
from ..services.rate_limit import SlidingWindowRateLimiter
from ..services.user_context_service import (
    extract_and_update_user_context,
    retrieve_relevant_user_context,
)
from ..services.spaces_service import (
    enrich_notes_to_schemas,
    format_user_label,
    get_accessible_note,
    get_user_space_ids,
    record_note_activity,
    require_space_membership,
    resolve_user_labels,
)
from ..worker import (
    _load_custom_instructions,
    _merge_dict_items,
    _merge_into_target_note,
    _merge_tags,
    _stamp_action_items,
    process_audio_note_direct,
    structure_note,
    transcribe_note,
)

router = APIRouter()

IS_SYNC_AI = os.getenv("AI_SYNC_PROCESS", "true").strip().lower() in {"1", "true", "yes"}
MAX_AUDIO_UPLOAD_BYTES = int(os.getenv("MAX_AUDIO_UPLOAD_MB", "25")) * 1024 * 1024
ai_rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)

DEFAULT_MEDIA_DIR = "/tmp/media" if (os.getenv("VERCEL") or os.getenv("LAYERO")) else "/app/media"
MEDIA_DIR = os.getenv("MEDIA_DIR", DEFAULT_MEDIA_DIR)
try:
    os.makedirs(MEDIA_DIR, exist_ok=True)
except OSError:
    MEDIA_DIR = "/tmp/media"
    os.makedirs(MEDIA_DIR, exist_ok=True)


def _enforce_ai_rate_limit(request: Request, current_user: AuthUser) -> None:
    key = current_user.user_id or (request.client.host if request.client else "unknown")
    if not ai_rate_limiter.allow(key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много запросов к AI. Подождите минуту.",
        )


def _sanitize_audio_filename(client_id: str, original_filename: str | None) -> str:
    raw_ext = os.path.splitext(original_filename or "")[1].lower()
    ext = raw_ext if re.fullmatch(r"\.[a-z0-9]{1,8}", raw_ext) else ".webm"
    safe_client_id = re.sub(r"[^a-zA-Z0-9._-]", "_", os.path.basename(client_id))[:64] or uuid4().hex
    return os.path.join(MEDIA_DIR, f"{safe_client_id}{ext}")


async def _read_audio_upload(file: UploadFile) -> bytes:
    content = await file.read(MAX_AUDIO_UPLOAD_BYTES + 1)
    if not content:
        raise HTTPException(status_code=422, detail="Аудиофайл пустой")
    if len(content) > MAX_AUDIO_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Размер аудиофайла превышает лимит ({MAX_AUDIO_UPLOAD_BYTES // (1024 * 1024)} МБ)",
        )
    return content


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


def _parse_optional_uuid(raw: str | None) -> UUID | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if not cleaned or cleaned.lower() in {"null", "none", "personal"}:
        return None
    try:
        return UUID(cleaned)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid space_id UUID") from exc


async def _single_note_schema(db: AsyncSession, note: Note) -> NoteRead:
    schemas = await enrich_notes_to_schemas(db, [note])
    return schemas[0]


@router.post("/audio", response_model=NoteRead, status_code=status.HTTP_201_CREATED)
async def create_audio_note(
    request: Request,
    file: UploadFile = File(...),
    client_id: str = Form(...),
    recorded_at: str | None = Form(None),
    duration_sec: int | None = Form(None),
    hint_tag: str | None = Form(None),
    source: str = Form("app"),
    auto_structure: bool = Form(False),
    space_id: str | None = Form(None),
    kind: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    _enforce_ai_rate_limit(request, current_user)
    parsed_space_id = _parse_optional_uuid(space_id)
    if parsed_space_id is not None:
        await require_space_membership(db, parsed_space_id, current_user.user_id)

    result = await db.execute(select(Note).where(Note.client_id == client_id))
    existing = result.scalar_one_or_none()
    if existing:
        await get_accessible_note(db, existing.id, current_user.user_id)
        stale_sec = (
            (datetime.now(timezone.utc) - existing.updated_at).total_seconds()
            if existing.updated_at
            else 999.0
        )
        if existing.status == NoteStatus.queued.value and stale_sec > 20 and (IS_SYNC_AI or not auto_structure):
            existing = await transcribe_note(db, existing, audio_mime=file.content_type)
            if auto_structure and existing.status == NoteStatus.transcribed.value:
                existing = await structure_note(
                    db,
                    existing,
                    allow_merge=True,
                    user_timezone=request.headers.get("X-Timezone"),
                )
        return await _single_note_schema(db, existing)

    parsed_recorded_at = _parse_recorded_at(recorded_at)
    file_path = _sanitize_audio_filename(client_id, file.filename)

    content = await _read_audio_upload(file)
    async with aiofiles.open(file_path, "wb") as out_file:
        await out_file.write(content)

    tags = [hint_tag.strip()] if hint_tag and hint_tag.strip() else []
    title = f"Голосовая заметка #{tags[0]}" if tags else "Голосовая заметка"
    resolved_kind = kind.strip().lower() if kind and kind.strip().lower() in {"task", "idea"} else "note"

    note = Note(
        user_id=current_user.user_id,
        space_id=parsed_space_id,
        created_by=current_user.user_id,
        updated_by=current_user.user_id,
        client_id=client_id,
        source=source,
        recorded_at=parsed_recorded_at,
        duration_sec=duration_sec,
        audio_path=file_path,
        title=title,
        summary="Сохранено на сервере и ожидает расшифровки.",
        tags=tags,
        kind=resolved_kind,
        status=NoteStatus.queued.value,
    )
    db.add(note)
    try:
        await db.flush()
        record_note_activity(db, note.id, current_user.user_id, "created", details=title)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        again = await db.execute(select(Note).where(Note.client_id == client_id))
        existing_after_race = again.scalar_one_or_none()
        if existing_after_race:
            await get_accessible_note(db, existing_after_race.id, current_user.user_id)
            return await _single_note_schema(db, existing_after_race)
        raise
    await db.refresh(note)

    explicit_hint_kind = resolved_kind if resolved_kind in {"task", "idea"} else None
    if IS_SYNC_AI and auto_structure and get_ai_provider() == "gemini":
        note = await process_audio_note_direct(
            db,
            note,
            audio_bytes=content,
            audio_mime=file.content_type,
            allow_merge=True,
            user_timezone=request.headers.get("X-Timezone"),
            hint_kind=explicit_hint_kind,
        )
    elif IS_SYNC_AI or not auto_structure:
        note = await transcribe_note(db, note, audio_bytes=content, audio_mime=file.content_type)
        if auto_structure and note.status == NoteStatus.transcribed.value:
            note = await structure_note(
                db,
                note,
                allow_merge=True,
                user_timezone=request.headers.get("X-Timezone"),
                hint_kind=explicit_hint_kind,
            )
    return await _single_note_schema(db, note)


@router.post("/text", response_model=NoteRead, status_code=status.HTTP_201_CREATED)
async def create_text_note(
    request: Request,
    payload: NoteCreateText,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    _enforce_ai_rate_limit(request, current_user)
    if payload.space_id is not None:
        await require_space_membership(db, payload.space_id, current_user.user_id)

    result = await db.execute(select(Note).where(Note.client_id == payload.client_id))
    existing = result.scalar_one_or_none()
    if existing:
        await get_accessible_note(db, existing.id, current_user.user_id)
        return await _single_note_schema(db, existing)

    tags = [payload.hint_tag.strip()] if payload.hint_tag and payload.hint_tag.strip() else []
    text_body = payload.text or ""
    title = text_body[:64]
    resolved_kind = payload.kind if payload.kind in {"task", "idea"} else "note"

    note = Note(
        user_id=current_user.user_id,
        space_id=payload.space_id,
        created_by=current_user.user_id,
        updated_by=current_user.user_id,
        client_id=payload.client_id,
        source=payload.source,
        recorded_at=payload.recorded_at or datetime.now(timezone.utc),
        duration_sec=None,
        raw_transcript=text_body,
        title=title,
        summary="Сохранено на сервере и ожидает структурирования.",
        tags=tags,
        kind=resolved_kind,
        status=NoteStatus.queued.value,
    )
    db.add(note)
    try:
        await db.flush()
        record_note_activity(db, note.id, current_user.user_id, "created", details=title)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        again = await db.execute(select(Note).where(Note.client_id == payload.client_id))
        existing_after_race = again.scalar_one_or_none()
        if existing_after_race:
            await get_accessible_note(db, existing_after_race.id, current_user.user_id)
            return await _single_note_schema(db, existing_after_race)
        raise
    await db.refresh(note)
    if IS_SYNC_AI:
        note = await structure_note(
            db,
            note,
            allow_merge=True,
            user_timezone=request.headers.get("X-Timezone"),
            hint_kind=resolved_kind if resolved_kind in {"task", "idea"} else None,
        )
    return await _single_note_schema(db, note)


@router.post("/transcribe")
async def transcribe_speech_only(
    request: Request,
    file: UploadFile = File(...),
    current_user: AuthUser = Depends(get_current_user),
):
    _enforce_ai_rate_limit(request, current_user)
    audio_bytes = await _read_audio_upload(file)
    transcript = await transcribe_audio_with_ai(
        audio_bytes=audio_bytes,
        filename=file.filename or "query.webm",
        content_type=file.content_type,
    )
    return {"text": transcript}


async def _bg_retranscribe_note(note_id: UUID, audio_mime: str | None, user_timezone: str | None) -> None:
    from ..deps import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Note).where(Note.id == note_id).with_for_update(skip_locked=True)
        )
        note = result.scalar_one_or_none()
        if not note:
            return
        if get_ai_provider() == "gemini":
            await process_audio_note_direct(
                session,
                note,
                audio_mime=audio_mime,
                allow_merge=True,
                user_timezone=user_timezone,
            )
            return
        note = await transcribe_note(session, note, audio_mime=audio_mime)
        if note.status == NoteStatus.transcribed.value:
            await structure_note(session, note, allow_merge=True, user_timezone=user_timezone)


@router.post("/{note_id}/transcribe", response_model=NoteRead)
async def transcribe_existing_note(
    request: Request,
    note_id: UUID,
    file: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    _enforce_ai_rate_limit(request, current_user)
    note = await get_accessible_note(db, note_id, current_user.user_id)

    audio_bytes: bytes | None = None
    audio_mime: str | None = None
    if file is not None:
        audio_bytes = await _read_audio_upload(file)
        audio_mime = file.content_type
        file_path = _sanitize_audio_filename(note.client_id, file.filename)
        async with aiofiles.open(file_path, "wb") as out_file:
            await out_file.write(audio_bytes)
        note.audio_path = file_path

    if audio_bytes is None and (not note.audio_path or not os.path.isfile(note.audio_path)):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Аудиозапись уже удалена с сервера — повторная расшифровка недоступна",
        )

    note.status = NoteStatus.queued.value
    note.error_message = None
    note.updated_by = current_user.user_id
    await db.commit()
    await db.refresh(note)

    if not IS_SYNC_AI:
        import asyncio

        asyncio.create_task(
            _bg_retranscribe_note(note.id, audio_mime, request.headers.get("X-Timezone"))
        )
        return await _single_note_schema(db, note)

    note = await transcribe_note(db, note, audio_bytes=audio_bytes, audio_mime=audio_mime)
    return await _single_note_schema(db, note)


@router.post("/{note_id}/structure", response_model=NoteRead)
async def structure_existing_note(
    request: Request,
    note_id: UUID,
    payload: NoteReprocessRequest | None = Body(None),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    _enforce_ai_rate_limit(request, current_user)
    note = await get_accessible_note(db, note_id, current_user.user_id)
    if payload and payload.tags is not None:
        note.tags = [t.strip() for t in payload.tags if t.strip()]
    note.status = NoteStatus.queued.value if not IS_SYNC_AI else note.status
    note.error_message = None
    note.updated_by = current_user.user_id
    await db.commit()
    await db.refresh(note)

    if not IS_SYNC_AI:
        return await _single_note_schema(db, note)

    note = await structure_note(db, note, allow_merge=True, user_timezone=request.headers.get("X-Timezone"))
    return await _single_note_schema(db, note)


@router.post("/{note_id}/append", response_model=NoteRead)
async def append_to_note(
    request: Request,
    note_id: UUID,
    file: UploadFile | None = File(None),
    text: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    _enforce_ai_rate_limit(request, current_user)
    note = await get_accessible_note(db, note_id, current_user.user_id)

    addition_text = (text or "").strip()
    if file is not None:
        audio_bytes = await _read_audio_upload(file)
        addition_text = await transcribe_audio_with_ai(
            audio_bytes=audio_bytes,
            filename=file.filename or "append.webm",
            content_type=file.content_type,
        )

    if not addition_text:
        raise HTTPException(status_code=422, detail="Either 'file' or non-empty 'text' is required")

    custom_instructions = await _load_custom_instructions(db, current_user.user_id)
    dynamic_context = await retrieve_relevant_user_context(
        db,
        addition_text,
        current_user.user_id,
        space_id=note.space_id,
        top_k=5,
    )
    ai_result = await structure_text_with_ai(
        addition_text,
        note.tags or [],
        custom_instructions=custom_instructions,
        dynamic_context=dynamic_context,
        user_timezone=request.headers.get("X-Timezone"),
    )

    note = await get_accessible_note(db, note_id, current_user.user_id, for_update=True)
    base_transcript = (note.raw_transcript or "").strip()
    note.raw_transcript = (
        f"{base_transcript}\n\n{addition_text}" if base_transcript else addition_text
    )

    addition_summary = str(ai_result.get("summary") or "").strip()
    if addition_summary:
        base_summary = (note.summary or "").strip()
        if not base_summary or base_summary.startswith("Сохранено на сервере"):
            note.summary = addition_summary
        elif addition_summary not in base_summary:
            note.summary = f"{base_summary}\n{addition_summary}"

    stamped_incoming = _stamp_action_items(ai_result.get("action_items"), current_user.user_id)
    if not stamped_incoming and addition_text:
        stamped_incoming = _stamp_action_items(
            [{"id": f"a-{uuid4().hex[:8]}", "text": addition_text[:200], "done": False}],
            current_user.user_id,
        )
    note.action_items = _merge_dict_items(note.action_items, stamped_incoming, limit=25)
    note.tags = _merge_tags(note.tags, ai_result.get("tags"), limit=8)
    if not note.due_at and ai_result.get("due_at"):
        note.due_at = ai_result.get("due_at")
    note.updated_by = current_user.user_id
    note.status = NoteStatus.structured.value

    record_note_activity(
        db,
        note.id,
        current_user.user_id,
        "append",
        details=addition_text[:200],
    )
    await db.commit()
    await db.refresh(note)
    await extract_and_update_user_context(db, note, current_user.user_id)
    return await _single_note_schema(db, note)


@router.post("/{note_id}/actions", response_model=NoteRead)
async def add_note_action(
    note_id: UUID,
    payload: ActionCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    note = await get_accessible_note(db, note_id, current_user.user_id, for_update=True)
    clean_text = payload.text.strip()
    if not clean_text:
        raise HTTPException(status_code=422, detail="Action text cannot be empty")

    action_id = (payload.id or "").strip() or f"a-{uuid4().hex[:8]}"
    items = [dict(i) for i in (note.action_items or []) if isinstance(i, dict)]
    if not any(str(i.get("id")) == action_id for i in items):
        items.append(
            {
                "id": action_id,
                "text": clean_text,
                "done": False,
                "created_by": current_user.user_id,
                "completed_by": None,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        note.action_items = items
        note.updated_by = current_user.user_id
        record_note_activity(db, note.id, current_user.user_id, "action_added", details=clean_text)
        await db.commit()
        await db.refresh(note)

    return await _single_note_schema(db, note)


@router.post("/{note_id}/actions/{action_id}/toggle", response_model=NoteRead)
async def toggle_note_action(
    note_id: UUID,
    action_id: str,
    payload: ActionToggleRequest,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    note = await get_accessible_note(db, note_id, current_user.user_id, for_update=True)
    items = [dict(i) for i in (note.action_items or []) if isinstance(i, dict)]
    found_item: dict | None = None
    for item in items:
        if str(item.get("id")) == action_id:
            item["done"] = payload.done
            item["completed_by"] = current_user.user_id if payload.done else None
            item["updated_at"] = datetime.now(timezone.utc).isoformat()
            found_item = item
            break

    if found_item is None:
        raise HTTPException(status_code=404, detail="Action item not found")

    note.action_items = items
    note.updated_by = current_user.user_id
    record_note_activity(
        db,
        note.id,
        current_user.user_id,
        "action_completed" if payload.done else "action_reopened",
        details=str(found_item.get("text") or ""),
    )
    await db.commit()
    await db.refresh(note)
    return await _single_note_schema(db, note)


@router.get("/{note_id}/related", response_model=list[RelatedNoteRef])
async def get_related_notes(
    note_id: UUID,
    limit: int = Query(5, ge=1, le=15),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    note = await get_accessible_note(db, note_id, current_user.user_id)
    items = await find_related_notes(db, note, current_user.user_id, limit=limit)
    return [RelatedNoteRef(**item) for item in items]


@router.get("/{note_id}/activity", response_model=list[NoteActivityRead])
async def get_note_activity(
    note_id: UUID,
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    await get_accessible_note(db, note_id, current_user.user_id)
    rows = (
        await db.execute(
            select(NoteActivity)
            .where(NoteActivity.note_id == note_id)
            .order_by(NoteActivity.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()

    labels = await resolve_user_labels(db, [r.user_id for r in rows])
    return [
        NoteActivityRead(
            id=r.id,
            note_id=r.note_id,
            user_id=r.user_id,
            user_label=labels.get(r.user_id or "", format_user_label(None, r.user_id)),
            action=r.action,
            details=r.details or "",
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("", response_model=list[NoteRead])
@router.get("/", response_model=list[NoteRead], include_in_schema=False)
async def list_notes(
    space_id: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    stmt = select(Note)
    user_id = current_user.user_id

    if space_id == "personal":
        stmt = stmt.where(Note.space_id.is_(None))
        if user_id:
            stmt = stmt.where(or_(Note.created_by == user_id, Note.user_id == user_id))
    elif space_id and space_id != "all":
        parsed_sid = _parse_optional_uuid(space_id)
        if parsed_sid is None:
            return []
        await require_space_membership(db, parsed_sid, user_id)
        stmt = stmt.where(Note.space_id == parsed_sid)
    elif user_id:
        user_space_ids = await get_user_space_ids(db, user_id)
        personal_filter = (Note.space_id.is_(None)) & (
            or_(Note.created_by == user_id, Note.user_id == user_id)
        )
        if user_space_ids:
            stmt = stmt.where(or_(personal_filter, Note.space_id.in_(user_space_ids)))
        else:
            stmt = stmt.where(personal_filter)

    stmt = (
        stmt.order_by(Note.recorded_at.desc(), Note.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    notes = list((await db.execute(stmt)).scalars().all())
    return await enrich_notes_to_schemas(db, notes)


@router.get("/search", response_model=list[NoteSearchHit])
async def search_notes_semantic(
    q: str = Query(..., min_length=1, max_length=300),
    space_id: str | None = Query(None),
    limit: int = Query(15, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    parsed_sid: UUID | None = None
    if space_id and space_id not in {"all", "personal"}:
        parsed_sid = _parse_optional_uuid(space_id)
        if parsed_sid is not None:
            await require_space_membership(db, parsed_sid, current_user.user_id)

    notes = await load_user_notes_scope(db, current_user.user_id, space_id=parsed_sid, limit=250)
    if space_id == "personal":
        notes = [n for n in notes if n.space_id is None]

    ranked = rank_notes_by_query(notes, q, top_k=limit)
    if not ranked:
        return []

    schemas = await enrich_notes_to_schemas(db, [note for _, note in ranked])
    return [
        NoteSearchHit(note=schema, score=round(score, 3))
        for (score, _), schema in zip(ranked, schemas)
    ]


@router.post("/ask", response_model=NotesAskResponse)
async def ask_notes(
    request: Request,
    payload: NotesAskRequest,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    _enforce_ai_rate_limit(request, current_user)
    if payload.space_id is not None:
        await require_space_membership(db, payload.space_id, current_user.user_id)
    try:
        result = await ask_notes_knowledge_base(
            db,
            current_user.user_id,
            payload.question,
            space_id=payload.space_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return NotesAskResponse(
        answer=result["answer"],
        sources=[NoteSourceRef(**src) for src in result["sources"]],
        mode=result["mode"],
    )


@router.get("/digest", response_model=WeeklyDigestResponse)
async def get_weekly_digest(
    request: Request,
    days: int = Query(7, ge=1, le=30),
    space_id: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    _enforce_ai_rate_limit(request, current_user)
    parsed_sid: UUID | None = None
    if space_id and space_id not in {"all", "personal"}:
        parsed_sid = _parse_optional_uuid(space_id)
        if parsed_sid is not None:
            await require_space_membership(db, parsed_sid, current_user.user_id)

    data = await build_weekly_digest(
        db,
        current_user.user_id,
        space_id=parsed_sid,
        days=days,
        personal_only=(space_id == "personal"),
    )
    return WeeklyDigestResponse(**data)


def _note_to_obsidian_markdown(note: Note) -> str:
    safe_title = (note.title or "Заметка").replace('"', '\\"')
    tags_yaml = ", ".join(f'"{t}"' for t in (note.tags or []))
    recorded_iso = note.recorded_at.isoformat() if note.recorded_at else ""
    lines = [
        "---",
        f'title: "{safe_title}"',
        f"recorded_at: {recorded_iso}",
        f"source: {note.source}",
        f"status: {note.status}",
        f"tags: [{tags_yaml}]",
        "---",
        "",
        f"# {note.title or 'Заметка'}",
        "",
    ]
    if note.summary:
        lines.extend([f"> {note.summary.strip()}", ""])
    actions = [a for a in (note.action_items or []) if isinstance(a, dict) and a.get("text")]
    if actions:
        lines.append("## Задачи")
        for item in actions:
            mark = "x" if item.get("done") else " "
            lines.append(f"- [{mark}] {item.get('text')}")
        lines.append("")
    if note.raw_transcript:
        lines.extend(["## Расшифровка", "", note.raw_transcript.strip(), ""])
    return "\n".join(lines)


@router.get("/export/markdown")
async def export_notes_markdown(
    format: str = Query("zip", pattern="^(zip|single)$"),
    space_id: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    parsed_sid: UUID | None = None
    if space_id and space_id not in {"all", "personal"}:
        parsed_sid = _parse_optional_uuid(space_id)
        if parsed_sid is not None:
            await require_space_membership(db, parsed_sid, current_user.user_id)

    notes = await load_user_notes_scope(db, current_user.user_id, space_id=parsed_sid, limit=500)
    if space_id == "personal":
        notes = [n for n in notes if n.space_id is None]

    if format == "single":
        body = "\n\n---\n\n".join(_note_to_obsidian_markdown(n) for n in notes)
        return Response(
            content=body.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="popolochkam-notes.md"'},
        )

    buf = io.BytesIO()
    used_names: set[str] = set()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, note in enumerate(notes, start=1):
            date_prefix = note.recorded_at.strftime("%Y-%m-%d") if note.recorded_at else "note"
            slug = re.sub(r"[^\w\s-]+", "", note.title or "note", flags=re.UNICODE).strip()
            slug = re.sub(r"\s+", "_", slug)[:48] or f"note_{idx}"
            filename = f"{date_prefix}_{slug}.md"
            if filename in used_names:
                filename = f"{date_prefix}_{slug}_{idx}.md"
            used_names.add(filename)
            zf.writestr(filename, _note_to_obsidian_markdown(note).encode("utf-8"))

    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="popolochkam-obsidian.zip"'},
    )


def _escape_ics(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


@router.get("/export/calendar.ics")
async def export_notes_calendar(
    space_id: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    parsed_sid: UUID | None = None
    if space_id and space_id not in {"all", "personal"}:
        parsed_sid = _parse_optional_uuid(space_id)
        if parsed_sid is not None:
            await require_space_membership(db, parsed_sid, current_user.user_id)

    notes = await load_user_notes_scope(db, current_user.user_id, space_id=parsed_sid, limit=300)
    if space_id == "personal":
        notes = [n for n in notes if n.space_id is None]

    now_utc = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Popolochkam//KnowledgeExport//RU",
        "CALSCALE:GREGORIAN",
    ]
    for note in notes:
        has_open_tasks = any(
            isinstance(a, dict) and not a.get("done")
            for a in (note.action_items or [])
        )
        if not note.due_at and not has_open_tasks:
            continue
        start_dt = note.due_at or note.recorded_at or datetime.now(timezone.utc)
        if start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=timezone.utc)
        end_dt = start_dt + timedelta(hours=1)
        open_list = [
            str(a.get("text"))
            for a in (note.action_items or [])
            if isinstance(a, dict) and not a.get("done") and a.get("text")
        ]
        desc = note.summary or ""
        if open_list:
            desc = (desc + "\nЗадачи: " + "; ".join(open_list)).strip()
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{note.id}@popolochkam.app",
            f"DTSTAMP:{now_utc}",
            f"DTSTART:{start_dt.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
            f"DTEND:{end_dt.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
            f"SUMMARY:{_escape_ics(note.title or 'Заметка')}",
            f"DESCRIPTION:{_escape_ics(desc)}",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")

    return Response(
        content="\r\n".join(lines).encode("utf-8"),
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="popolochkam-tasks.ics"'},
    )


@router.get("/{note_id}", response_model=NoteRead)
async def get_note(
    note_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    note = await get_accessible_note(db, note_id, current_user.user_id)
    return await _single_note_schema(db, note)


@router.get("/{note_id}/audio")
async def get_audio(
    note_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    note = await get_accessible_note(db, note_id, current_user.user_id)
    if not note.audio_path or not os.path.isfile(note.audio_path):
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
    note = await get_accessible_note(db, note_id, current_user.user_id)
    update_data = payload.model_dump(exclude_unset=True)

    if "space_id" in update_data and update_data["space_id"] is not None:
        await require_space_membership(db, update_data["space_id"], current_user.user_id)

    for field, value in update_data.items():
        setattr(note, field, value)
    note.updated_by = current_user.user_id
    record_note_activity(
        db,
        note.id,
        current_user.user_id,
        "edited",
        details=", ".join(sorted(update_data.keys())),
    )
    await db.commit()
    await db.refresh(note)
    if "title" in update_data or "summary" in update_data:
        await extract_and_update_user_context(db, note, current_user.user_id)
    return await _single_note_schema(db, note)


@router.post("/{note_id}/merge/confirm", response_model=NoteRead)
async def confirm_note_merge(
    note_id: UUID,
    payload: NoteMergeConfirmRequest | None = Body(None),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    note = await get_accessible_note(db, note_id, current_user.user_id, for_update=True)
    target_id = (
        payload.target_note_id
        if payload and payload.target_note_id
        else note.merge_candidate_note_id
    )
    if not target_id:
        raise HTTPException(status_code=422, detail="Нет заметки-кандидата для объединения")
    if target_id == note.id:
        raise HTTPException(status_code=422, detail="Нельзя объединить заметку саму с собой")

    target_note = await get_accessible_note(db, target_id, current_user.user_id, for_update=True)
    merged = await _merge_into_target_note(
        db,
        note,
        target_note,
        {
            "raw_transcript": note.raw_transcript,
            "summary": note.summary,
            "action_items": note.action_items or [],
            "tags": note.tags or [],
            "due_at": note.due_at,
        },
    )
    await extract_and_update_user_context(db, merged, current_user.user_id)
    return await _single_note_schema(db, merged)


@router.post("/{note_id}/merge/dismiss", response_model=NoteRead)
async def dismiss_note_merge(
    note_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    note = await get_accessible_note(db, note_id, current_user.user_id, for_update=True)
    note.merge_candidate_note_id = None
    note.updated_by = current_user.user_id
    record_note_activity(
        db,
        note.id,
        current_user.user_id,
        "merge_dismissed",
        details=note.title or "",
    )
    await db.commit()
    await db.refresh(note)
    return await _single_note_schema(db, note)


@router.post("/{note_id}/reprocess", response_model=NoteRead)
async def reprocess_note(
    request: Request,
    note_id: UUID,
    payload: NoteReprocessRequest | None = Body(None),
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    _enforce_ai_rate_limit(request, current_user)
    note = await get_accessible_note(db, note_id, current_user.user_id)
    if payload and payload.tags is not None:
        note.tags = [t.strip() for t in payload.tags if t.strip()]
    note.status = NoteStatus.queued.value
    note.error_message = None
    note.updated_by = current_user.user_id
    await db.commit()
    await db.refresh(note)
    if IS_SYNC_AI:
        note = await structure_note(db, note, allow_merge=False, user_timezone=request.headers.get("X-Timezone"))
    return await _single_note_schema(db, note)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    note_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
):
    note = await get_accessible_note(db, note_id, current_user.user_id)
    if note.audio_path and os.path.isfile(note.audio_path):
        os.remove(note.audio_path)
    await db.delete(note)
    await db.commit()
