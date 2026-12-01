import asyncio
import logging
import os
from typing import Any
from uuid import UUID

import aiofiles
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .deps import AsyncSessionLocal
from .models import Note, NoteStatus, UserProfile
from .services.ai_pipeline import process_audio_with_ai, structure_text_with_ai

logger = logging.getLogger(__name__)


async def _load_custom_instructions(session: AsyncSession, user_id: str | None) -> str | None:
    profile_key = user_id or "default"
    try:
        result = await session.execute(
            select(UserProfile).where(UserProfile.user_id == profile_key)
        )
        profile = result.scalar_one_or_none()
        if profile and profile.ai_instructions_enabled and profile.ai_instructions:
            cleaned = profile.ai_instructions.strip()
            return cleaned or None
    except Exception:
        logger.warning("Failed to load user profile instructions for %s", profile_key)
    return None


async def _load_existing_notes_context(
    session: AsyncSession,
    user_id: str | None,
    exclude_note_id: UUID,
    limit: int = 20,
) -> list[dict[str, Any]]:
    stmt = (
        select(Note.id, Note.title, Note.tags, Note.recorded_at)
        .where(Note.id != exclude_note_id)
        .where(Note.status == NoteStatus.structured.value)
    )
    if user_id:
        stmt = stmt.where(Note.user_id == user_id)
    stmt = stmt.order_by(Note.recorded_at.desc()).limit(limit)

    try:
        rows = (await session.execute(stmt)).all()
    except Exception:
        logger.warning("Failed to load existing notes context")
        return []

    return [
        {
            "id": str(row.id),
            "title": row.title or "",
            "tags": list(row.tags or []),
            "date": row.recorded_at.date().isoformat() if row.recorded_at else "",
        }
        for row in rows
    ]


def _merge_dict_items(
    existing: list[dict[str, Any]] | None,
    incoming: list[dict[str, Any]] | None,
    limit: int,
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in [*(existing or []), *(incoming or [])]:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        key = text.lower()
        if not key or key in seen:
            continue
        seen.add(key)
        merged.append(dict(item))
        if len(merged) >= limit:
            break
    return merged


def _merge_tags(existing: list[str] | None, incoming: list[str] | None, limit: int = 8) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for raw in [*(existing or []), *(incoming or [])]:
        tag = str(raw or "").strip().lstrip("#").lower()
        if tag and tag not in seen:
            seen.add(tag)
            merged.append(tag)
            if len(merged) >= limit:
                break
    return merged


async def _find_merge_target(
    session: AsyncSession,
    source_note: Note,
    target_note_id: str | None,
) -> Note | None:
    if not target_note_id:
        return None
    try:
        target_uuid = UUID(str(target_note_id))
    except ValueError:
        return None
    if target_uuid == source_note.id:
        return None

    stmt = select(Note).where(Note.id == target_uuid)
    if source_note.user_id:
        stmt = stmt.where(Note.user_id == source_note.user_id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def _merge_into_target_note(
    session: AsyncSession,
    source_note: Note,
    target_note: Note,
    ai_result: dict[str, Any],
    was_explicit_append: bool = False,
) -> Note:
    addition_transcript = str(ai_result.get("raw_transcript") or source_note.raw_transcript or "").strip()
    if addition_transcript:
        base_transcript = (target_note.raw_transcript or "").strip()
        target_note.raw_transcript = (
            f"{base_transcript}\n\n{addition_transcript}" if base_transcript else addition_transcript
        )

    new_title = str(ai_result.get("title") or "").strip()
    if was_explicit_append and new_title:
        target_note.title = new_title[:255]

    addition_summary = str(ai_result.get("summary") or "").strip()
    if addition_summary:
        base_summary = (target_note.summary or "").strip()
        if was_explicit_append or not base_summary or base_summary.startswith("Сохранено на сервере"):
            target_note.summary = addition_summary
        elif addition_summary not in base_summary:
            target_note.summary = f"{base_summary}\n{addition_summary}"

    target_note.action_items = _merge_dict_items(
        target_note.action_items,
        ai_result.get("action_items"),
        limit=12,
    )
    incoming_prompts = ai_result.get("ai_prompts")
    if incoming_prompts is None:
        incoming_prompts = ai_result.get("ai_questions")
    target_note.ai_questions = _merge_dict_items(
        target_note.ai_questions,
        incoming_prompts,
        limit=4,
    )
    target_note.tags = _merge_tags(target_note.tags, ai_result.get("tags"), limit=8)
    target_note.status = NoteStatus.structured.value
    target_note.error_message = None

    if source_note.audio_path and os.path.isfile(source_note.audio_path):
        try:
            os.remove(source_note.audio_path)
        except OSError:
            logger.warning("Failed to remove merged source audio %s", source_note.audio_path)

    await session.delete(source_note)
    await session.commit()
    await session.refresh(target_note)
    return target_note


def _build_target_note_context(target_note: Note) -> dict[str, Any]:
    return {
        "id": str(target_note.id),
        "title": target_note.title or "",
        "summary": target_note.summary or "",
        "tags": list(target_note.tags or []),
        "action_items": list(target_note.action_items or []),
    }


async def process_note(
    session: AsyncSession,
    note: Note,
    audio_bytes: bytes | None = None,
    audio_mime: str | None = None,
    allow_merge: bool = True,
    explicit_target_note_id: UUID | str | None = None,
) -> Note:
    try:
        custom_instructions = await _load_custom_instructions(session, note.user_id)

        explicit_target_note: Note | None = None
        if explicit_target_note_id:
            explicit_target_note = await _find_merge_target(
                session,
                note,
                str(explicit_target_note_id),
            )

        target_note_context = (
            _build_target_note_context(explicit_target_note)
            if explicit_target_note is not None
            else None
        )
        existing_notes = (
            await _load_existing_notes_context(session, note.user_id, note.id)
            if (allow_merge and explicit_target_note is None)
            else []
        )
        merged_input_tags = _merge_tags(
            explicit_target_note.tags if explicit_target_note else None,
            note.tags,
            limit=8,
        )

        ai_result: dict[str, Any] | None = None

        if note.audio_path and not note.raw_transcript:
            raw_bytes = audio_bytes
            if raw_bytes is None and os.path.isfile(note.audio_path):
                async with aiofiles.open(note.audio_path, "rb") as f:
                    raw_bytes = await f.read()

            if raw_bytes is None:
                raise FileNotFoundError(f"Audio file not available for note {note.id}")

            ai_result = await process_audio_with_ai(
                audio_bytes=raw_bytes,
                filename=os.path.basename(note.audio_path) or "note.webm",
                content_type=audio_mime,
                existing_tags=merged_input_tags,
                custom_instructions=custom_instructions,
                existing_notes=existing_notes,
                target_note_context=target_note_context,
            )
            note.raw_transcript = ai_result["raw_transcript"]
        elif note.raw_transcript:
            ai_result = await structure_text_with_ai(
                note.raw_transcript,
                merged_input_tags,
                custom_instructions=custom_instructions,
                existing_notes=existing_notes,
                target_note_context=target_note_context,
            )

        if ai_result is not None:
            if explicit_target_note is not None:
                return await _merge_into_target_note(
                    session,
                    note,
                    explicit_target_note,
                    ai_result,
                    was_explicit_append=True,
                )

            if allow_merge:
                target_note = await _find_merge_target(
                    session,
                    note,
                    ai_result.get("target_note_id"),
                )
                if target_note is not None:
                    return await _merge_into_target_note(
                        session,
                        note,
                        target_note,
                        ai_result,
                        was_explicit_append=False,
                    )

            note.title = ai_result["title"]
            note.summary = ai_result["summary"]
            note.action_items = ai_result["action_items"]
            prompts = ai_result.get("ai_prompts")
            if prompts is None:
                prompts = ai_result.get("ai_questions") or []
            note.ai_questions = prompts
            note.tags = ai_result["tags"]
            note.status = NoteStatus.structured.value
            note.error_message = None
            await session.commit()
            await session.refresh(note)
        return note
    except Exception as exc:
        await session.rollback()
        note.status = NoteStatus.failed.value
        note.error_message = str(exc)[:500]
        await session.commit()
        await session.refresh(note)
        logger.exception("Failed processing note %s", note.id)
        return note


async def process_next_batch(batch_size: int = 3) -> int:
    processed = 0
    async with AsyncSessionLocal() as session:
        stmt = (
            select(Note)
            .where(Note.status == NoteStatus.queued.value)
            .order_by(Note.created_at.asc())
            .with_for_update(skip_locked=True)
            .limit(batch_size)
        )
        result = await session.execute(stmt)
        notes = list(result.scalars().all())
        for note in notes:
            await process_note(session, note)
            processed += 1
    return processed


async def launch_worker(poll_interval: float = 2.0, batch_size: int = 3) -> None:
    try:
        while True:
            try:
                processed = await process_next_batch(batch_size=batch_size)
                if processed == 0:
                    await asyncio.sleep(poll_interval)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Worker loop error")
                await asyncio.sleep(poll_interval)
    except asyncio.CancelledError:
        logger.info("Background worker stopped")
