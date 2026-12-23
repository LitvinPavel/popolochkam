"""Superadmin-only Second Brain router (/api/v1/brain/*)."""

from __future__ import annotations

from datetime import datetime
import json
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
    BrainSpace,
    BrainThread,
)
from ..services.ai_pipeline import _normalize_gemini_audio_mime, synthesize_speech_with_gemini, transcribe_audio_with_ai
from ..services.ai_usage_service import get_ai_usage_summary
from ..services.brain_service import (
    ensure_index_file,
    filter_chunks_by_scopes,
    generate_brain_audio_reply,
    generate_brain_reply,
    normalize_memory_slug,
    resolve_pinned_chunks,
    retrieve_relevant_notes,
    select_relevant_chunks,
    sync_index_file,
)
from ..services.link_resolver_service import LinkResolverService
from urllib.parse import quote

from ..services.drive_brain_sync import (
    compute_content_hash,
    download_drive_picker_file,
    list_drive_picker_files,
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
    system_prompt: str = Field("", max_length=8000)
    pinned_doc_ids: list[str] = Field(default_factory=list)
    rag_scopes: list[str] = Field(default_factory=list)
    model_override: str | None = Field(None, max_length=96)
    flags: dict[str, Any] = Field(default_factory=dict)


class CategoryUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    system_prompt: str | None = Field(None, max_length=8000)
    pinned_doc_ids: list[str] | None = None
    rag_scopes: list[str] | None = None
    model_override: str | None = Field(None, max_length=96)
    flags: dict[str, Any] | None = None


class CategoryOut(BaseModel):
    id: str
    name: str
    system_prompt: str
    pinned_doc_ids: list[str] = Field(default_factory=list)
    rag_scopes: list[str] = Field(default_factory=list)
    model_override: str | None = None
    flags: dict[str, Any] = Field(default_factory=dict)
    sort_order: int
    thread_count: int
    created_at: datetime
    updated_at: datetime


class BrainSpaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field("", max_length=320)
    system_prompt: str = Field("", max_length=8000)
    pinned_doc_ids: list[str] = Field(default_factory=list)
    rag_scopes: list[str] = Field(default_factory=list)
    model_override: str | None = Field(None, max_length=96)
    flags: dict[str, Any] = Field(default_factory=dict)


class BrainSpaceUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=320)
    system_prompt: str | None = Field(None, max_length=8000)
    pinned_doc_ids: list[str] | None = None
    rag_scopes: list[str] | None = None
    model_override: str | None = Field(None, max_length=96)
    flags: dict[str, Any] | None = None


class BrainSpaceOut(BaseModel):
    id: str
    name: str
    description: str
    system_prompt: str
    pinned_doc_ids: list[str]
    rag_scopes: list[str]
    model_override: str | None = None
    flags: dict[str, Any]
    thread_count: int = 0
    created_at: datetime
    updated_at: datetime


class LinkResolveRequest(BaseModel):
    url: str = Field(..., min_length=4, max_length=2048)
    client_content: str | None = Field(None, max_length=120_000)
    client_title: str | None = Field(None, max_length=240)


class LinkResolveOut(BaseModel):
    url: str
    title: str
    markdown: str
    source: str
    status: str
    error: str | None = None
    char_count: int = 0
    fetched_at: str


class AttachedLinkIn(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)
    title: str = Field("", max_length=240)
    markdown: str = Field(..., min_length=1, max_length=20_000)
    source: str = Field("web", max_length=32)


class ThreadCreate(BaseModel):
    category_id: UUID
    title: str = Field("Новый чат", max_length=200)
    space_id: UUID | None = None
    system_prompt: str = Field("", max_length=8000)
    pinned_doc_ids: list[str] = Field(default_factory=list)
    rag_scopes: list[str] = Field(default_factory=list)
    model_override: str | None = Field(None, max_length=96)
    flags: dict[str, Any] = Field(default_factory=dict)


class ThreadUpdate(BaseModel):
    category_id: UUID | None = None
    title: str | None = Field(None, min_length=1, max_length=200)
    space_id: UUID | None = None
    system_prompt: str | None = Field(None, max_length=8000)
    pinned_doc_ids: list[str] | None = None
    rag_scopes: list[str] | None = None
    model_override: str | None = Field(None, max_length=96)
    flags: dict[str, Any] | None = None


class ThreadOut(BaseModel):
    id: str
    category_id: str
    space_id: str | None = None
    space_name: str | None = None
    title: str
    system_prompt: str = ""
    pinned_doc_ids: list[str] = Field(default_factory=list)
    rag_scopes: list[str] = Field(default_factory=list)
    model_override: str | None = None
    flags: dict[str, Any] = Field(default_factory=dict)
    message_count: int
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=16000)
    use_notes_context: bool = True
    input_mode: str = Field("text", max_length=16)
    attached_links: list[AttachedLinkIn] = Field(default_factory=list)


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


def _serialize_category(c: BrainCategory, thread_count: int = 0) -> CategoryOut:
    return CategoryOut(
        id=str(c.id),
        name=c.name,
        system_prompt=c.system_prompt or "",
        pinned_doc_ids=list(c.pinned_doc_ids or []),
        rag_scopes=list(c.rag_scopes or []),
        model_override=c.model_override,
        flags=dict(c.flags or {}),
        sort_order=int(c.sort_order or 0),
        thread_count=thread_count,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def _serialize_thread(t: BrainThread, message_count: int = 0, space_name: str | None = None) -> ThreadOut:
    return ThreadOut(
        id=str(t.id),
        category_id=str(t.category_id),
        space_id=str(t.space_id) if t.space_id else None,
        space_name=space_name,
        title=t.title,
        system_prompt=t.system_prompt or "",
        pinned_doc_ids=list(t.pinned_doc_ids or []),
        rag_scopes=list(t.rag_scopes or []),
        model_override=t.model_override,
        flags=dict(t.flags or {}),
        message_count=message_count,
        created_at=t.created_at,
        updated_at=t.updated_at,
    )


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


async def _get_user_space(db: AsyncSession, user_id: str, space_id: UUID) -> BrainSpace:
    sp = (
        await db.execute(
            select(BrainSpace).where(
                BrainSpace.id == space_id,
                BrainSpace.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if sp is None:
        raise HTTPException(status_code=404, detail="Пространство не найдено")
    return sp


def _serialize_space(sp: BrainSpace, thread_count: int = 0) -> BrainSpaceOut:
    return BrainSpaceOut(
        id=str(sp.id),
        name=sp.name,
        description=sp.description or "",
        system_prompt=sp.system_prompt or "",
        pinned_doc_ids=list(sp.pinned_doc_ids or []),
        rag_scopes=list(sp.rag_scopes or []),
        model_override=sp.model_override,
        flags=dict(sp.flags or {}),
        thread_count=thread_count,
        created_at=sp.created_at,
        updated_at=sp.updated_at,
    )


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
    if not cats:
        default_cat = BrainCategory(user_id=uid, name="Общее", system_prompt="", sort_order=0)
        db.add(default_cat)
        await db.commit()
        await db.refresh(default_cat)
        cats = [default_cat]
    counts_rows = (
        await db.execute(
            select(BrainThread.category_id, func.count(BrainThread.id))
            .where(BrainThread.user_id == uid)
            .group_by(BrainThread.category_id)
        )
    ).all()
    counts = {cid: int(cnt) for cid, cnt in counts_rows}
    return [_serialize_category(c, counts.get(c.id, 0)) for c in cats]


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
        pinned_doc_ids=[str(x).strip() for x in payload.pinned_doc_ids if str(x).strip()][:20],
        rag_scopes=[str(x).strip() for x in payload.rag_scopes if str(x).strip()][:20],
        model_override=(payload.model_override or "").strip() or None,
        flags=dict(payload.flags or {}),
    )
    db.add(cat)
    await db.commit()
    await db.refresh(cat)
    return _serialize_category(cat, 0)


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
    if payload.pinned_doc_ids is not None:
        cat.pinned_doc_ids = [str(x).strip() for x in payload.pinned_doc_ids if str(x).strip()][:20]
    if payload.rag_scopes is not None:
        cat.rag_scopes = [str(x).strip() for x in payload.rag_scopes if str(x).strip()][:20]
    if payload.model_override is not None:
        cat.model_override = payload.model_override.strip() or None
    if payload.flags is not None:
        cat.flags = dict(payload.flags)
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
    return _serialize_category(cat, int(cnt or 0))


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
    space_ids = {t.space_id for t in threads if t.space_id is not None}
    space_names: dict[UUID, str] = {}
    if space_ids:
        sp_rows = (
            await db.execute(
                select(BrainSpace.id, BrainSpace.name).where(
                    BrainSpace.user_id == uid,
                    BrainSpace.id.in_(space_ids),
                )
            )
        ).all()
        space_names = {sid: sname for sid, sname in sp_rows}
    return [
        _serialize_thread(t, counts.get(t.id, 0), space_names.get(t.space_id) if t.space_id else None)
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
    space_name: str | None = None
    if payload.space_id is not None:
        sp = await _get_user_space(db, uid, payload.space_id)
        space_name = sp.name
    thread = BrainThread(
        user_id=uid,
        category_id=payload.category_id,
        space_id=payload.space_id,
        title=(payload.title or "Новый чат").strip()[:200] or "Новый чат",
        system_prompt=(payload.system_prompt or "").strip(),
        pinned_doc_ids=[str(x).strip() for x in payload.pinned_doc_ids if str(x).strip()][:20],
        rag_scopes=[str(x).strip() for x in payload.rag_scopes if str(x).strip()][:20],
        model_override=(payload.model_override or "").strip() or None,
        flags=dict(payload.flags or {}),
    )
    db.add(thread)
    await db.commit()
    await db.refresh(thread)
    return _serialize_thread(thread, 0, space_name)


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
    if payload.category_id is not None:
        await _get_user_category(db, uid, payload.category_id)
        thread.category_id = payload.category_id
    if payload.title is not None:
        thread.title = payload.title.strip()[:200]
    if payload.system_prompt is not None:
        thread.system_prompt = payload.system_prompt.strip()
    if payload.pinned_doc_ids is not None:
        thread.pinned_doc_ids = [str(x).strip() for x in payload.pinned_doc_ids if str(x).strip()][:20]
    if payload.rag_scopes is not None:
        thread.rag_scopes = [str(x).strip() for x in payload.rag_scopes if str(x).strip()][:20]
    if payload.model_override is not None:
        thread.model_override = payload.model_override.strip() or None
    if payload.flags is not None:
        thread.flags = dict(payload.flags)
    space_name: str | None = None
    if payload.space_id is not None:
        sp = await _get_user_space(db, uid, payload.space_id)
        thread.space_id = sp.id
        space_name = sp.name
    elif thread.space_id is not None:
        sp = (
            await db.execute(select(BrainSpace).where(BrainSpace.id == thread.space_id))
        ).scalar_one_or_none()
        space_name = sp.name if sp else None
    await db.commit()
    await db.refresh(thread)
    cnt = (
        await db.execute(
            select(func.count(BrainMessage.id)).where(BrainMessage.thread_id == thread.id)
        )
    ).scalar_one()
    return _serialize_thread(thread, int(cnt or 0), space_name)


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
# Brain Spaces (3-layer personalization)
# ---------------------------------------------------------------------------


@router.get("/spaces", response_model=list[BrainSpaceOut])
async def list_spaces(
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    spaces = list(
        (
            await db.execute(
                select(BrainSpace)
                .where(BrainSpace.user_id == uid)
                .order_by(asc(BrainSpace.created_at))
            )
        )
        .scalars()
        .all()
    )
    cnt_rows = (
        await db.execute(
            select(BrainThread.space_id, func.count(BrainThread.id))
            .where(BrainThread.user_id == uid, BrainThread.space_id.is_not(None))
            .group_by(BrainThread.space_id)
        )
    ).all()
    counts = {sid: int(cnt) for sid, cnt in cnt_rows if sid is not None}
    return [_serialize_space(sp, counts.get(sp.id, 0)) for sp in spaces]


@router.post("/spaces", response_model=BrainSpaceOut, status_code=status.HTTP_201_CREATED)
async def create_space(
    payload: BrainSpaceCreate,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    sp = BrainSpace(
        user_id=uid,
        name=payload.name.strip(),
        description=(payload.description or "").strip()[:320],
        system_prompt=(payload.system_prompt or "").strip(),
        pinned_doc_ids=[str(x).strip() for x in payload.pinned_doc_ids if str(x).strip()][:20],
        rag_scopes=[str(x).strip() for x in payload.rag_scopes if str(x).strip()][:20],
        model_override=(payload.model_override or "").strip() or None,
        flags=dict(payload.flags or {}),
    )
    db.add(sp)
    await db.commit()
    await db.refresh(sp)
    return _serialize_space(sp, 0)


@router.patch("/spaces/{space_id}", response_model=BrainSpaceOut)
async def update_space(
    space_id: UUID,
    payload: BrainSpaceUpdate,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    sp = await _get_user_space(db, uid, space_id)
    if payload.name is not None:
        sp.name = payload.name.strip()
    if payload.description is not None:
        sp.description = payload.description.strip()[:320]
    if payload.system_prompt is not None:
        sp.system_prompt = payload.system_prompt.strip()
    if payload.pinned_doc_ids is not None:
        sp.pinned_doc_ids = [str(x).strip() for x in payload.pinned_doc_ids if str(x).strip()][:20]
    if payload.rag_scopes is not None:
        sp.rag_scopes = [str(x).strip() for x in payload.rag_scopes if str(x).strip()][:20]
    if payload.model_override is not None:
        sp.model_override = payload.model_override.strip() or None
    if payload.flags is not None:
        sp.flags = dict(payload.flags)
    await db.commit()
    await db.refresh(sp)
    cnt = (
        await db.execute(
            select(func.count(BrainThread.id)).where(
                BrainThread.user_id == uid,
                BrainThread.space_id == sp.id,
            )
        )
    ).scalar_one()
    return _serialize_space(sp, int(cnt or 0))


@router.delete("/spaces/{space_id}", status_code=status.HTTP_200_OK)
async def delete_space(
    space_id: UUID,
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    sp = await _get_user_space(db, uid, space_id)
    await db.delete(sp)
    await db.commit()
    return {"status": "deleted"}


# ---------------------------------------------------------------------------
# Lightweight Link Resolver (no headless browsers)
# ---------------------------------------------------------------------------

_link_resolver = LinkResolverService()


@router.post("/links/resolve", response_model=LinkResolveOut)
async def resolve_link(
    payload: LinkResolveRequest,
    current_user: AuthUser = Depends(require_superadmin),
):
    try:
        result = await _link_resolver.resolve(
            payload.url,
            client_content=payload.client_content,
            client_title=payload.client_title,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return LinkResolveOut(**result.to_dict())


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


MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_TOTAL_ATTACHMENTS_BYTES = 20 * 1024 * 1024
MAX_ATTACHMENTS_COUNT = 5
ALLOWED_TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".log"}


async def _run_chat_turn(
    *,
    db: AsyncSession,
    uid: str,
    thread: BrainThread,
    user_text: str,
    use_notes_context: bool,
    input_mode: str,
    attached_links: list[dict[str, Any]],
    attachments: list[dict[str, Any]],
) -> ChatTurnResponse:
    category = await _get_user_category(db, uid, thread.category_id)
    space: BrainSpace | None = None
    if thread.space_id is not None:
        space = (
            await db.execute(
                select(BrainSpace).where(
                    BrainSpace.id == thread.space_id,
                    BrainSpace.user_id == uid,
                )
            )
        ).scalar_one_or_none()

    merged_flags: dict[str, Any] = {}
    if space:
        merged_flags.update(dict(space.flags or {}))
    merged_flags.update(dict(category.flags or {}))
    merged_flags.update(dict(thread.flags or {}))
    effective_notes_ctx = use_notes_context and bool(merged_flags.get("use_notes_context", True))
    effective_index_ctx = bool(merged_flags.get("use_memory_index", True))

    merged_pinned_ids: list[str] = []
    for source_list in (
        list(space.pinned_doc_ids or []) if space else [],
        list(category.pinned_doc_ids or []),
        list(thread.pinned_doc_ids or []),
    ):
        for doc_id in source_list:
            s = str(doc_id).strip()
            if s and s not in merged_pinned_ids:
                merged_pinned_ids.append(s)

    effective_rag_scopes = (
        list(thread.rag_scopes or [])
        or list(category.rag_scopes or [])
        or (list(space.rag_scopes or []) if space else [])
    )
    effective_model_override = (
        (thread.model_override or "").strip()
        or (category.model_override or "").strip()
        or ((space.model_override or "").strip() if space else "")
        or None
    )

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
    pinned_chunks = resolve_pinned_chunks(all_chunks, merged_pinned_ids) if merged_pinned_ids else []
    pinned_ids = {c.id for c in pinned_chunks}
    scoped_pool = (
        filter_chunks_by_scopes([c for c in all_chunks if c.id not in pinned_ids], effective_rag_scopes)
        if effective_rag_scopes
        else [c for c in all_chunks if c.id not in pinned_ids]
    )
    relevant_chunks = select_relevant_chunks(user_text, scoped_pool, top_k=4)
    relevant_notes = (
        await retrieve_relevant_notes(db, uid, user_text, top_k=5)
        if effective_notes_ctx
        else []
    )

    local_thread_prompt = (thread.system_prompt or "").strip()
    effective_local_name = thread.title if local_thread_prompt else (space.name if space else None)
    effective_local_prompt = local_thread_prompt or (space.system_prompt if space else None)

    try:
        reply_text, suggestions, used_model = await generate_brain_reply(
            index_content=(index_file.content or "") if effective_index_ctx else "",
            relevant_chunks=relevant_chunks,
            relevant_notes=relevant_notes,
            category_name=category.name,
            category_prompt=category.system_prompt or "",
            history=[{"role": m.role, "content": m.content} for m in prior_msgs],
            user_message=user_text,
            space_name=effective_local_name,
            space_prompt=effective_local_prompt,
            pinned_chunks=pinned_chunks,
            rag_scopes=effective_rag_scopes or None,
            model_override=effective_model_override,
            attached_links=attached_links,
            attachments=attachments,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Ошибка обращения к AI: {exc}",
        ) from exc

    normalized_input_mode = "audio" if input_mode == "audio" else "text"
    user_meta: dict[str, Any] = {"input_mode": normalized_input_mode}
    if attached_links:
        user_meta["attached_links"] = [
            {"url": l.get("url"), "title": l.get("title"), "source": l.get("source")}
            for l in attached_links[:5]
        ]
    if attachments:
        user_meta["attachments"] = [
            {"filename": a.get("filename"), "mime_type": a.get("mime_type"), "size": len(a.get("data_bytes") or b"")}
            for a in attachments[:MAX_ATTACHMENTS_COUNT]
        ]
    user_msg = BrainMessage(
        thread_id=thread.id,
        role="user",
        content=user_text,
        meta_json=user_meta,
    )
    used_slugs = [ch.slug for ch in [*pinned_chunks, *relevant_chunks]]
    assistant_msg = BrainMessage(
        thread_id=thread.id,
        role="assistant",
        content=reply_text,
        meta_json={
            "model": used_model,
            "space_name": space.name if space else None,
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
    user_text = payload.content.strip()
    if not user_text:
        if payload.attached_links:
            user_text = "Изучи прикреплённую ссылку." if len(payload.attached_links) == 1 else "Изучи прикреплённые ссылки."
        else:
            raise HTTPException(status_code=400, detail="Сообщение не может быть пустым")
    return await _run_chat_turn(
        db=db,
        uid=uid,
        thread=thread,
        user_text=user_text,
        use_notes_context=payload.use_notes_context,
        input_mode=payload.input_mode,
        attached_links=[item.model_dump() for item in payload.attached_links],
        attachments=[],
    )


@router.post("/threads/{thread_id}/messages/multipart", response_model=ChatTurnResponse)
async def send_message_multipart(
    thread_id: UUID,
    content: str = Form(...),
    use_notes_context: bool = Form(True),
    attached_links_json: str = Form("[]"),
    files: list[UploadFile] = File(default=[]),
    current_user: AuthUser = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    await ensure_schema_initialized()
    uid = current_user.user_id or ""
    thread = await _get_user_thread(db, uid, thread_id)
    user_text = (content or "").strip()
    if not user_text:
        has_links = (attached_links_json or "[]").strip() not in ("", "[]", "null")
        if has_links or len(files) > 0:
            user_text = "Изучи прикреплённые материалы."
        else:
            raise HTTPException(status_code=400, detail="Сообщение не может быть пустым")
    if len(files) > MAX_ATTACHMENTS_COUNT:
        raise HTTPException(status_code=400, detail=f"Можно прикрепить не более {MAX_ATTACHMENTS_COUNT} файлов")

    try:
        raw_links = json.loads(attached_links_json or "[]")
        attached_links = [
            AttachedLinkIn.model_validate(item).model_dump()
            for item in (raw_links if isinstance(raw_links, list) else [])[:5]
        ]
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Некорректный формат attached_links_json: {exc}") from exc

    attachments: list[dict[str, Any]] = []
    total_bytes = 0
    for f in files:
        data = await f.read()
        if not data:
            continue
        if len(data) > MAX_ATTACHMENT_BYTES:
            raise HTTPException(status_code=413, detail=f"Файл {f.filename or ''} больше лимита 10 МБ")
        total_bytes += len(data)
        if total_bytes > MAX_TOTAL_ATTACHMENTS_BYTES:
            raise HTTPException(status_code=413, detail="Суммарный размер вложений превышает 20 МБ")
        fname = (f.filename or "file").strip()
        mime = (f.content_type or "").lower().split(";")[0].strip()
        ext = "." + fname.rsplit(".", 1)[-1].lower() if "." in fname else ""
        if mime.startswith("audio/"):
            mime = _normalize_gemini_audio_mime(fname, mime)
        elif not (mime.startswith(("image/", "text/")) or mime == "application/pdf" or ext in ALLOWED_TEXT_EXTENSIONS):
            raise HTTPException(status_code=415, detail=f"Неподдерживаемый тип файла: {fname}")
        attachments.append({"filename": fname, "mime_type": mime or "text/plain", "data_bytes": data})

    return await _run_chat_turn(
        db=db,
        uid=uid,
        thread=thread,
        user_text=user_text,
        use_notes_context=use_notes_context,
        input_mode="text",
        attached_links=attached_links,
        attachments=attachments,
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


# ---------------------------------------------------------------------------
# Google Drive Picker Endpoints (browse & attach files in /brain)
# ---------------------------------------------------------------------------


class DrivePickerFileOut(BaseModel):
    id: str
    name: str
    mime_type: str
    size: int | None = None
    modified_time: str | None = None
    icon_kind: str = "file"
    web_view_link: str | None = None


class DrivePickerListOut(BaseModel):
    configured: bool
    auth_mode: str
    files: list[DrivePickerFileOut] = Field(default_factory=list)


@router.get("/drive/files", response_model=DrivePickerListOut)
async def list_google_drive_files(
    q: str = Query("", max_length=120),
    page_size: int = Query(30, ge=1, le=100),
    current_user: AuthUser = Depends(require_superadmin),
):
    try:
        data = await list_drive_picker_files(query=q, page_size=page_size)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Не удалось получить список файлов с Google Диска: {exc}",
        ) from exc
    return DrivePickerListOut(**data)


@router.get("/drive/files/{file_id}/download")
async def download_google_drive_file(
    file_id: str,
    current_user: AuthUser = Depends(require_superadmin),
):
    try:
        result = await download_drive_picker_file(file_id)
    except ValueError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Не удалось загрузить файл с Google Диска: {exc}",
        ) from exc

    encoded_name = quote(result["filename"], safe="")
    return Response(
        content=result["content_bytes"],
        media_type=result["mime_type"] or "application/octet-stream",
        headers={
            "X-Drive-Filename": encoded_name,
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}",
            "Cache-Control": "no-store",
        },
    )
