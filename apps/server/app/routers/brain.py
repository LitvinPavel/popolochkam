"""Superadmin-only Second Brain router (/api/v1/brain/*)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import AuthUser, require_superadmin
from ..deps import ensure_schema_initialized, get_db
from ..models import (
    BrainCategory,
    BrainMemoryBackup,
    BrainMemoryFile,
    BrainMessage,
    BrainThread,
)
from ..services.ai_pipeline import _normalize_gemini_audio_mime, synthesize_speech_with_gemini, transcribe_audio_with_ai
from ..services.ai_usage_service import get_ai_usage_summary
from ..services.brain_service import (
    ensure_index_file,
    generate_brain_audio_reply,
    generate_brain_reply,
    normalize_memory_slug,
    retrieve_relevant_notes,
    select_relevant_chunks,
    sync_index_file,
)
from ..services.drive_brain_sync import (
    compute_content_hash,
    schedule_debounced_push,
    serialize_sync_status,
    sync_user_brain_memory,
)

router = APIRouter(tags=["brain"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    system_prompt: str = Field("", max_length=4000)


class CategoryUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    system_prompt: str | None = Field(None, max_length=4000)


class CategoryOut(BaseModel):
    id: str
    name: str
    system_prompt: str
    sort_order: int
    thread_count: int
    created_at: datetime
    updated_at: datetime


class ThreadCreate(BaseModel):
    category_id: UUID
    title: str = Field("Новый чат", max_length=200)


class ThreadUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class ThreadOut(BaseModel):
    id: str
    category_id: str
    title: str
    message_count: int
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=16000)
    use_notes_context: bool = True
    input_mode: str = Field("text", max_length=16)


class MessageOut(BaseModel):
    id: str
    thread_id: str
    role: str
    content: str
    meta: dict[str, Any]
    created_at: datetime


class ChatTurnResponse(BaseModel):
    user_message: MessageOut
    assistant_message: MessageOut
    thread_title: str
    used_memory_slugs: list[str]
    used_notes: list[dict[str, Any]]
    used_model: str


class MemoryFileCreate(BaseModel):
    slug: str = Field(..., min_length=1, max_length=120)
    title: str = Field(..., min_length=1, max_length=160)
    description: str = Field("", max_length=320)
    content: str = Field("", max_length=60000)
    append: bool = False


class MemoryFileUpdate(BaseModel):
    slug: str | None = Field(None, min_length=1, max_length=120)
    title: str | None = Field(None, min_length=1, max_length=160)
    description: str | None = Field(None, max_length=320)
    content: str | None = Field(None, max_length=60000)


class MemoryFileOut(BaseModel):
    id: str
    slug: str
    title: str
    description: str
    content: str
    is_index: bool
    drive_file_id: str | None = None
    drive_mime_type: str | None = None
    drive_modified_time: datetime | None = None
    last_synced_at: datetime | None = None
    sync_status: str = "local"
    sync_error: str | None = None
    backup_count: int = 0
    created_at: datetime
    updated_at: datetime


class MemoryBackupOut(BaseModel):
    id: str
    memory_file_id: str
    slug: str
    source: str
    content: str
    content_hash: str
    created_at: datetime


class SyncStatusOut(BaseModel):
    configured: bool
    auth_mode: str
    folder_configured: bool
    last_sync_at: str | None = None
    last_status: str
    last_error: str | None = None
    last_summary: dict[str, Any]
    interval_sec: int


class TtsRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=8000)
    voice_name: str | None = Field(None, max_length=64)
    style: str = Field("", max_length=200)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _serialize_message(m: BrainMessage) -> MessageOut:
    return MessageOut(
        id=str(m.id),
        thread_id=str(m.thread_id),
        role=m.role,
        content=m.content,
        meta=dict(m.meta_json or {}),
        created_at=m.created_at,
    )


def _serialize_memory(f: BrainMemoryFile, backup_count: int = 0) -> MemoryFileOut:
    return MemoryFileOut(
        id=str(f.id),
        slug=f.slug,
        title=f.title,
        description=f.description or "",
        content=f.content or "",
        is_index=bool(f.is_index),
        drive_file_id=f.drive_file_id,
        drive_mime_type=f.drive_mime_type,
        drive_modified_time=f.drive_modified_time,
        last_synced_at=f.last_synced_at,
        sync_status=f.sync_status or "local",
        sync_error=f.sync_error,
        backup_count=backup_count,
        created_at=f.created_at,
        updated_at=f.updated_at,
    )


async def _get_user_category(db: AsyncSession, user_id: str, category_id: UUID) -> BrainCategory:
    cat = (
        await db.execute(
            select(BrainCategory).where(
                BrainCategory.id == category_id,
                BrainCategory.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if cat is None:
        raise HTTPException(status_code=404, detail="Категория не найдена")
    return cat


async def _get_user_thread(db: AsyncSession, user_id: str, thread_id: UUID) -> BrainThread:
    thread = (
        await db.execute(
            select(BrainThread).where(
                BrainThread.id == thread_id,
                BrainThread.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if thread is None:
        raise HTTPException(status_code=404, detail="Чат не найден")
    return thread


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------


@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    cats = list(
        (
            await db.execute(
                select(BrainCategory)
                .where(BrainCategory.user_id == uid)
                .order_by(asc(BrainCategory.sort_order), asc(BrainCategory.created_at))
            )
        )
        .scalars()
        .all()
    )
    counts_rows = (
        await db.execute(
            select(BrainThread.category_id, func.count(BrainThread.id))
            .where(BrainThread.user_id == uid)
            .group_by(BrainThread.category_id)
        )
    ).all()
    counts = {cid: int(cnt) for cid, cnt in counts_rows}
    return [
        CategoryOut(
            id=str(c.id),
            name=c.name,
            system_prompt=c.system_prompt or "",
            sort_order=int(c.sort_order or 0),
            thread_count=counts.get(c.id, 0),
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in cats
    ]


@router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
async def create_category(
    payload: CategoryCreate,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    cat = BrainCategory(
        user_id=uid,
        name=payload.name.strip(),
        system_prompt=(payload.system_prompt or "").strip(),
    )
    db.add(cat)
    await db.commit()
    await db.refresh(cat)
    return CategoryOut(
        id=str(cat.id),
        name=cat.name,
        system_prompt=cat.system_prompt or "",
        sort_order=int(cat.sort_order or 0),
        thread_count=0,
        created_at=cat.created_at,
        updated_at=cat.updated_at,
    )


@router.patch("/categories/{category_id}", response_model=CategoryOut)
async def update_category(
    category_id: UUID,
    payload: CategoryUpdate,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    cat = await _get_user_category(db, uid, category_id)
    if payload.name is not None:
        cat.name = payload.name.strip()
    if payload.system_prompt is not None:
        cat.system_prompt = payload.system_prompt.strip()
    await db.commit()
    await db.refresh(cat)
    cnt = (
        await db.execute(
            select(func.count(BrainThread.id)).where(
                BrainThread.user_id == uid,
                BrainThread.category_id == cat.id,
            )
        )
    ).scalar_one()
    return CategoryOut(
        id=str(cat.id),
        name=cat.name,
        system_prompt=cat.system_prompt or "",
        sort_order=int(cat.sort_order or 0),
        thread_count=int(cnt or 0),
        created_at=cat.created_at,
        updated_at=cat.updated_at,
    )


@router.delete("/categories/{category_id}", status_code=status.HTTP_200_OK)
async def delete_category(
    category_id: UUID,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    cat = await _get_user_category(db, uid, category_id)
    await db.delete(cat)
    await db.commit()
    return {"status": "deleted"}


# ---------------------------------------------------------------------------
# Threads
# ---------------------------------------------------------------------------


@router.get("/threads", response_model=list[ThreadOut])
async def list_threads(
    category_id: UUID | None = Query(None),
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    stmt = select(BrainThread).where(BrainThread.user_id == uid)
    if category_id is not None:
        stmt = stmt.where(BrainThread.category_id == category_id)
    stmt = stmt.order_by(desc(BrainThread.updated_at))
    threads = list((await db.execute(stmt)).scalars().all())
    thread_ids = [t.id for t in threads]
    counts: dict[UUID, int] = {}
    if thread_ids:
        rows = (
            await db.execute(
                select(BrainMessage.thread_id, func.count(BrainMessage.id))
                .where(BrainMessage.thread_id.in_(thread_ids))
                .group_by(BrainMessage.thread_id)
            )
        ).all()
        counts = {tid: int(cnt) for tid, cnt in rows}
    return [
        ThreadOut(
            id=str(t.id),
            category_id=str(t.category_id),
            title=t.title,
            message_count=counts.get(t.id, 0),
            created_at=t.created_at,
            updated_at=t.updated_at,
        )
        for t in threads
    ]


@router.post("/threads", response_model=ThreadOut, status_code=status.HTTP_201_CREATED)
async def create_thread(
    payload: ThreadCreate,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    await _get_user_category(db, uid, payload.category_id)
    thread = BrainThread(
        user_id=uid,
        category_id=payload.category_id,
        title=(payload.title or "Новый чат").strip()[:200] or "Новый чат",
    )
    db.add(thread)
    await db.commit()
    await db.refresh(thread)
    return ThreadOut(
        id=str(thread.id),
        category_id=str(thread.category_id),
        title=thread.title,
        message_count=0,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


@router.patch("/threads/{thread_id}", response_model=ThreadOut)
async def update_thread(
    thread_id: UUID,
    payload: ThreadUpdate,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    thread = await _get_user_thread(db, uid, thread_id)
    thread.title = payload.title.strip()[:200]
    await db.commit()
    await db.refresh(thread)
    cnt = (
        await db.execute(
            select(func.count(BrainMessage.id)).where(BrainMessage.thread_id == thread.id)
        )
    ).scalar_one()
    return ThreadOut(
        id=str(thread.id),
        category_id=str(thread.category_id),
        title=thread.title,
        message_count=int(cnt or 0),
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


@router.delete("/threads/{thread_id}", status_code=status.HTTP_200_OK)
async def delete_thread(
    thread_id: UUID,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    thread = await _get_user_thread(db, uid, thread_id)
    await db.delete(thread)
    await db.commit()
    return {"status": "deleted"}


# ---------------------------------------------------------------------------
# Messages & Chat
# ---------------------------------------------------------------------------


@router.get("/threads/{thread_id}/messages", response_model=list[MessageOut])
async def list_messages(
    thread_id: UUID,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    thread = await _get_user_thread(db, uid, thread_id)
    msgs = list(
        (
            await db.execute(
                select(BrainMessage)
                .where(BrainMessage.thread_id == thread.id)
                .order_by(asc(BrainMessage.created_at))
            )
        )
        .scalars()
        .all()
    )
    return [_serialize_message(m) for m in msgs]


@router.post("/threads/{thread_id}/messages", response_model=ChatTurnResponse)
async def send_message(
    thread_id: UUID,
    payload: MessageCreate,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    thread = await _get_user_thread(db, uid, thread_id)
    category = await _get_user_category(db, uid, thread.category_id)
    user_text = payload.content.strip()
    if not user_text:
        raise HTTPException(status_code=400, detail="Сообщение не может быть пустым")

    prior_msgs = list(
        (
            await db.execute(
                select(BrainMessage)
                .where(BrainMessage.thread_id == thread.id)
                .order_by(asc(BrainMessage.created_at))
            )
        )
        .scalars()
        .all()
    )

    index_file = await ensure_index_file(db, uid)
    all_chunks = list(
        (
            await db.execute(
                select(BrainMemoryFile).where(
                    BrainMemoryFile.user_id == uid,
                    BrainMemoryFile.is_index.is_(False),
                )
            )
        )
        .scalars()
        .all()
    )
    relevant_chunks = select_relevant_chunks(user_text, all_chunks, top_k=4)
    relevant_notes = (
        await retrieve_relevant_notes(db, uid, user_text, top_k=5)
        if payload.use_notes_context
        else []
    )

    try:
        reply_text, suggestions, used_model = await generate_brain_reply(
            index_content=index_file.content or "",
            relevant_chunks=relevant_chunks,
            relevant_notes=relevant_notes,
            category_name=category.name,
            category_prompt=category.system_prompt or "",
            history=[{"role": m.role, "content": m.content} for m in prior_msgs],
            user_message=user_text,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Ошибка обращения к AI: {exc}",
        ) from exc

    normalized_input_mode = "audio" if payload.input_mode == "audio" else "text"
    user_msg = BrainMessage(
        thread_id=thread.id,
        role="user",
        content=user_text,
        meta_json={"input_mode": normalized_input_mode},
    )
    used_slugs = [ch.slug for ch in relevant_chunks]
    assistant_msg = BrainMessage(
        thread_id=thread.id,
        role="assistant",
        content=reply_text,
        meta_json={
            "model": used_model,
            "memory_suggestions": suggestions,
            "used_memory_slugs": used_slugs,
            "used_notes": relevant_notes,
        },
    )
    db.add(user_msg)
    db.add(assistant_msg)

    if not prior_msgs and thread.title == "Новый чат":
        first_line = user_text.splitlines()[0].strip()
        thread.title = (first_line[:60] + "…") if len(first_line) > 60 else first_line

    thread.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(user_msg)
    await db.refresh(assistant_msg)

    return ChatTurnResponse(
        user_message=_serialize_message(user_msg),
        assistant_message=_serialize_message(assistant_msg),
        thread_title=thread.title,
        used_memory_slugs=used_slugs,
        used_notes=relevant_notes,
        used_model=used_model,
    )


@router.post("/threads/{thread_id}/messages/audio", response_model=ChatTurnResponse)
async def send_audio_message(
    thread_id: UUID,
    file: UploadFile = File(...),
    use_notes_context: bool = Form(True),
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    thread = await _get_user_thread(db, uid, thread_id)
    category = await _get_user_category(db, uid, thread.category_id)

    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Аудиофайл пуст")
    if len(audio_bytes) > MAX_TRANSCRIBE_BYTES:
        raise HTTPException(status_code=413, detail="Аудиофайл слишком большой (макс. 20 МБ)")

    audio_mime = _normalize_gemini_audio_mime(file.filename or "voice.webm", file.content_type)
    prior_msgs = list(
        (
            await db.execute(
                select(BrainMessage)
                .where(BrainMessage.thread_id == thread.id)
                .order_by(asc(BrainMessage.created_at))
            )
        )
        .scalars()
        .all()
    )
    index_file = await ensure_index_file(db, uid)

    try:
        user_transcript, reply_text, suggestions, used_model = await generate_brain_audio_reply(
            audio_bytes=audio_bytes,
            audio_mime_type=audio_mime,
            index_content=index_file.content or "",
            category_name=category.name,
            category_prompt=category.system_prompt or "",
            history=[{"role": m.role, "content": m.content} for m in prior_msgs],
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Ошибка обращения к AI: {exc}",
        ) from exc

    user_msg = BrainMessage(
        thread_id=thread.id,
        role="user",
        content=user_transcript,
        meta_json={"input_mode": "audio"},
    )
    assistant_msg = BrainMessage(
        thread_id=thread.id,
        role="assistant",
        content=reply_text,
        meta_json={
            "model": used_model,
            "memory_suggestions": suggestions,
            "used_memory_slugs": [],
            "used_notes": [],
        },
    )
    db.add(user_msg)
    db.add(assistant_msg)

    if not prior_msgs and thread.title == "Новый чат":
        first_line = user_transcript.splitlines()[0].strip()
        thread.title = (first_line[:60] + "…") if len(first_line) > 60 else first_line

    thread.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(user_msg)
    await db.refresh(assistant_msg)

    return ChatTurnResponse(
        user_message=_serialize_message(user_msg),
        assistant_message=_serialize_message(assistant_msg),
        thread_title=thread.title,
        used_memory_slugs=[],
        used_notes=[],
        used_model=used_model,
    )


# ---------------------------------------------------------------------------
# Memory Files (index.md + modular chunks)
# ---------------------------------------------------------------------------


@router.get("/memory", response_model=list[MemoryFileOut])
async def list_memory_files(
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    await ensure_index_file(db, uid)
    await db.commit()
    files = list(
        (
            await db.execute(
                select(BrainMemoryFile)
                .where(BrainMemoryFile.user_id == uid)
                .order_by(desc(BrainMemoryFile.is_index), asc(BrainMemoryFile.slug))
            )
        )
        .scalars()
        .all()
    )
    backup_rows = (
        await db.execute(
            select(BrainMemoryBackup.memory_file_id, func.count(BrainMemoryBackup.id))
            .where(BrainMemoryBackup.user_id == uid)
            .group_by(BrainMemoryBackup.memory_file_id)
        )
    ).all()
    backup_counts = {fid: int(cnt) for fid, cnt in backup_rows}
    return [_serialize_memory(f, backup_count=backup_counts.get(f.id, 0)) for f in files]


@router.get("/memory/sync/status", response_model=SyncStatusOut)
async def get_memory_sync_status(
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    data = await serialize_sync_status(db, uid)
    await db.commit()
    return SyncStatusOut(**data)


@router.post("/memory/sync", response_model=SyncStatusOut)
async def trigger_memory_sync(
    current_user: AuthUser = Depends(require_superadmin),
):
    uid = current_user.user_id or ""
    data = await sync_user_brain_memory(uid)
    return SyncStatusOut(**data)


@router.post("/memory", response_model=MemoryFileOut, status_code=status.HTTP_201_CREATED)
async def upsert_memory_file(
    payload: MemoryFileCreate,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    slug = normalize_memory_slug(payload.slug)
    if slug == "index.md":
        index_file = await ensure_index_file(db, uid)
        if payload.append and payload.content.strip():
            index_file.content = f"{(index_file.content or '').rstrip()}\n{payload.content.strip()}\n"
        else:
            index_file.content = payload.content
        if payload.description:
            index_file.description = payload.description.strip()[:320]
        index_file.sync_status = "pending_push"
        index_file.sync_error = None
        await sync_index_file(db, uid)
        await db.commit()
        await db.refresh(index_file)
        schedule_debounced_push(uid)
        return _serialize_memory(index_file)

    existing = (
        await db.execute(
            select(BrainMemoryFile).where(
                BrainMemoryFile.user_id == uid,
                BrainMemoryFile.slug == slug,
            )
        )
    ).scalar_one_or_none()
    if existing:
        if payload.append and payload.content.strip():
            existing.content = (
                f"{(existing.content or '').rstrip()}\n\n{payload.content.strip()}\n"
                if (existing.content or "").strip()
                else payload.content.strip() + "\n"
            )
        else:
            existing.content = payload.content
        if payload.title.strip():
            existing.title = payload.title.strip()[:160]
        if payload.description.strip():
            existing.description = payload.description.strip()[:320]
        existing.sync_status = "pending_push"
        existing.sync_error = None
        target = existing
    else:
        target = BrainMemoryFile(
            user_id=uid,
            slug=slug,
            title=payload.title.strip()[:160],
            description=payload.description.strip()[:320],
            content=payload.content.strip() + ("\n" if payload.content.strip() else ""),
            is_index=False,
            sync_status="pending_push",
            sync_error=None,
        )
        db.add(target)
        await db.flush()

    await sync_index_file(db, uid)
    await db.commit()
    await db.refresh(target)
    schedule_debounced_push(uid)
    return _serialize_memory(target)


@router.put("/memory/{file_id}", response_model=MemoryFileOut)
async def update_memory_file(
    file_id: UUID,
    payload: MemoryFileUpdate,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    target = (
        await db.execute(
            select(BrainMemoryFile).where(
                BrainMemoryFile.id == file_id,
                BrainMemoryFile.user_id == uid,
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="Файл памяти не найден")

    if payload.slug is not None and not target.is_index:
        new_slug = normalize_memory_slug(payload.slug)
        if new_slug == "index.md":
            raise HTTPException(status_code=400, detail="Имя index.md зарезервировано")
        target.slug = new_slug
    if payload.title is not None:
        target.title = payload.title.strip()[:160]
    if payload.description is not None:
        target.description = payload.description.strip()[:320]
    if payload.content is not None:
        target.content = payload.content
    target.sync_status = "pending_push"
    target.sync_error = None

    await sync_index_file(db, uid)
    await db.commit()
    await db.refresh(target)
    schedule_debounced_push(uid)
    return _serialize_memory(target)


@router.get("/memory/{file_id}/backups", response_model=list[MemoryBackupOut])
async def list_memory_backups(
    file_id: UUID,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    target = (
        await db.execute(
            select(BrainMemoryFile).where(
                BrainMemoryFile.id == file_id,
                BrainMemoryFile.user_id == uid,
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="Файл памяти не найден")

    backups = list(
        (
            await db.execute(
                select(BrainMemoryBackup)
                .where(
                    BrainMemoryBackup.memory_file_id == file_id,
                    BrainMemoryBackup.user_id == uid,
                )
                .order_by(desc(BrainMemoryBackup.created_at))
            )
        )
        .scalars()
        .all()
    )
    return [
        MemoryBackupOut(
            id=str(b.id),
            memory_file_id=str(b.memory_file_id),
            slug=b.slug,
            source=b.source,
            content=b.content,
            content_hash=b.content_hash,
            created_at=b.created_at,
        )
        for b in backups
    ]


@router.post("/memory/{file_id}/backups/{backup_id}/restore", response_model=MemoryFileOut)
async def restore_memory_backup(
    file_id: UUID,
    backup_id: UUID,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    target = (
        await db.execute(
            select(BrainMemoryFile).where(
                BrainMemoryFile.id == file_id,
                BrainMemoryFile.user_id == uid,
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="Файл памяти не найден")

    backup = (
        await db.execute(
            select(BrainMemoryBackup).where(
                BrainMemoryBackup.id == backup_id,
                BrainMemoryBackup.memory_file_id == file_id,
                BrainMemoryBackup.user_id == uid,
            )
        )
    ).scalar_one_or_none()
    if backup is None:
        raise HTTPException(status_code=404, detail="Резервная копия не найдена")

    current_content = target.content or ""
    db.add(
        BrainMemoryBackup(
            memory_file_id=target.id,
            user_id=uid,
            slug=target.slug,
            source="local",
            content=current_content,
            content_hash=compute_content_hash(current_content),
        )
    )
    target.content = backup.content
    target.sync_status = "pending_push"
    target.sync_error = None
    await sync_index_file(db, uid)
    await db.commit()
    await db.refresh(target)
    backup_cnt = (
        await db.execute(
            select(func.count(BrainMemoryBackup.id)).where(
                BrainMemoryBackup.memory_file_id == target.id,
                BrainMemoryBackup.user_id == uid,
            )
        )
    ).scalar_one()
    schedule_debounced_push(uid)
    return _serialize_memory(target, backup_count=int(backup_cnt or 0))


@router.delete("/memory/{file_id}", status_code=status.HTTP_200_OK)
async def delete_memory_file(
    file_id: UUID,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    target = (
        await db.execute(
            select(BrainMemoryFile).where(
                BrainMemoryFile.id == file_id,
                BrainMemoryFile.user_id == uid,
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="Файл памяти не найден")
    if target.is_index:
        raise HTTPException(status_code=400, detail="Нельзя удалить основной файл index.md")

    await db.delete(target)
    await db.flush()
    await sync_index_file(db, uid)
    await db.commit()
    return {"status": "deleted"}


# ---------------------------------------------------------------------------
# Text-to-Speech (Gemini 3.8 Flash TTS with Flash-Lite fallback)
# ---------------------------------------------------------------------------


MAX_TRANSCRIBE_BYTES = 20 * 1024 * 1024


@router.post("/transcribe")
async def transcribe_brain_audio(
    file: UploadFile = File(...),
    current_user: AuthUser = Depends(require_superadmin),
):
    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Аудиофайл пуст")
    if len(audio_bytes) > MAX_TRANSCRIBE_BYTES:
        raise HTTPException(status_code=413, detail="Аудиофайл слишком большой (макс. 20 МБ)")
    try:
        transcript = await transcribe_audio_with_ai(
            audio_bytes=audio_bytes,
            filename=file.filename or "voice.webm",
            content_type=file.content_type,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Не удалось расшифровать аудио: {exc}",
        ) from exc
    return {"text": transcript}


@router.post("/tts")
async def synthesize_tts(
    payload: TtsRequest,
    current_user: AuthUser = Depends(require_superadmin),
):
    try:
        audio_bytes, mime_type, used_model = await synthesize_speech_with_gemini(
            payload.text,
            voice_name=payload.voice_name,
            style=payload.style,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Не удалось озвучить ответ: {exc}",
        ) from exc

    return Response(
        content=audio_bytes,
        media_type=mime_type,
        headers={
            "X-TTS-Model": used_model,
            "Cache-Control": "no-store",
        },
    )


@router.get("/usage")
async def get_usage_limits(
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    return await get_ai_usage_summary(db)
