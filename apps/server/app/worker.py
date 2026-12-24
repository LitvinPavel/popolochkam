import asyncio
from datetime import datetime, timezone
import logging
import os
import re
from typing import Any
from uuid import UUID

import aiofiles
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .deps import AsyncSessionLocal
from .models import Note, NoteStatus, Space, SpaceMember, UserProfile
from .services.ai_pipeline import (
    process_audio_with_ai,
    structure_text_with_ai,
    transcribe_audio_with_ai,
)
from .services.spaces_service import get_user_space_ids, record_note_activity
from .services.user_context_service import (
    extract_and_update_user_context,
    retrieve_relevant_user_context,
)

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


async def _load_available_spaces(
    session: AsyncSession,
    user_id: str | None,
) -> list[dict[str, Any]]:
    if not user_id:
        return []
    try:
        rows = (
            await session.execute(
                select(Space.id, Space.name, Space.ai_routing_hint)
                .join(SpaceMember, SpaceMember.space_id == Space.id)
                .where(SpaceMember.user_id == user_id)
                .order_by(Space.created_at.asc())
                .limit(15)
            )
        ).all()
    except Exception:
        logger.warning("Failed to load available spaces for %s", user_id)
        return []

    return [
        {
            "id": str(row.id),
            "name": row.name,
            "ai_routing_hint": row.ai_routing_hint or "",
        }
        for row in rows
    ]


def _stamp_action_items(
    items: list[dict[str, Any]] | None,
    author_id: str | None,
) -> list[dict[str, Any]]:
    now_iso = datetime.now(timezone.utc).isoformat()
    stamped: list[dict[str, Any]] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        copy = dict(item)
        if author_id and not copy.get("created_by"):
            copy["created_by"] = author_id
        if not copy.get("updated_at"):
            copy["updated_at"] = now_iso
        stamped.append(copy)
    return stamped


async def _load_existing_notes_context(
    session: AsyncSession,
    user_id: str | None,
    exclude_note_id: UUID,
    space_id: UUID | None = None,
    limit: int = 30,
) -> list[dict[str, Any]]:
    stmt = (
        select(Note.id, Note.title, Note.summary, Note.action_items, Note.tags, Note.recorded_at)
        .where(Note.id != exclude_note_id)
        .where(Note.status == NoteStatus.structured.value)
    )
    if space_id is not None:
        stmt = stmt.where(Note.space_id == space_id)
    elif user_id:
        space_ids = await get_user_space_ids(session, user_id)
        if space_ids:
            stmt = stmt.where(
                or_(
                    Note.space_id.in_(space_ids),
                    (Note.space_id.is_(None)) & (or_(Note.created_by == user_id, Note.user_id == user_id)),
                )
            )
        else:
            stmt = stmt.where(Note.space_id.is_(None)).where(
                or_(Note.created_by == user_id, Note.user_id == user_id)
            )
    stmt = stmt.order_by(Note.recorded_at.desc()).limit(limit)

    try:
        rows = (await session.execute(stmt)).all()
    except Exception:
        logger.warning("Failed to load existing notes context")
        return []

    items: list[dict[str, Any]] = []
    for row in rows:
        action_texts = [
            str(a.get("text") or "").strip()
            for a in (row.action_items or [])
            if isinstance(a, dict) and a.get("text")
        ]
        raw_snippet = (row.summary or "").strip() or "; ".join(action_texts[:4])
        items.append(
            {
                "id": str(row.id),
                "title": row.title or "",
                "snippet": raw_snippet[:120],
                "tags": list(row.tags or []),
                "date": row.recorded_at.date().isoformat() if row.recorded_at else "",
            }
        )
    return items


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


_EXPLICIT_MERGE_INTENT_RE = re.compile(
    r"\b(дополн\w*|допиш\w*|объедин\w*|прикреп\w*|добав\w*\s+(?:в|к)\s+(?:заметк\w*|спис\w*|дел\w*|иде\w*|не[йё]|ту|эту|прошл\w*)|(?:в|к)\s+(?:ту\s+же\s+)?(?:заметк\w*|спис\w*))\b",
    flags=re.IGNORECASE,
)
_MERGE_STOPWORDS = {
    "хочу", "надо", "нужно", "можно", "пожалуйста", "давай", "буду",
    "дополнить", "дополни", "добавить", "добавь", "дописать", "допиши",
    "объединить", "объедини", "заметка", "заметку", "заметке", "заметки",
    "список", "списку", "списке", "эту", "этот", "этой", "прошлую",
    "туда", "сюда", "ещё", "еще", "про", "для", "или", "как", "что", "это",
}


def _tokenize_for_merge(text: str) -> list[str]:
    tokens = re.findall(r"[а-яА-ЯёЁa-zA-Z0-9]{3,}", (text or "").lower())
    return [t for t in tokens if t not in _MERGE_STOPWORDS]


def _fallback_match_merge_target(
    transcript: str,
    existing_notes: list[dict[str, Any]],
) -> str | None:
    if not transcript or not existing_notes:
        return None
    if not _EXPLICIT_MERGE_INTENT_RE.search(transcript):
        return None

    query_tokens = _tokenize_for_merge(transcript)
    if not query_tokens:
        return None

    best_id: str | None = None
    best_score = 0.0
    for item in existing_notes:
        title_tokens = _tokenize_for_merge(str(item.get("title") or ""))
        tag_tokens = _tokenize_for_merge(" ".join(str(t) for t in (item.get("tags") or [])))
        snippet_tokens = _tokenize_for_merge(str(item.get("snippet") or ""))

        score = 0.0
        for qt in query_tokens:
            q_stem = qt[:5] if len(qt) >= 5 else qt[:4]
            if any(tt == qt or (len(q_stem) >= 4 and tt.startswith(q_stem)) for tt in title_tokens):
                score += 2.0
            elif any(tg == qt or (len(q_stem) >= 4 and tg.startswith(q_stem)) for tg in tag_tokens):
                score += 1.5
            elif any(st == qt or (len(q_stem) >= 4 and st.startswith(q_stem)) for st in snippet_tokens):
                score += 1.0

        if score > best_score:
            best_score = score
            best_id = str(item.get("id") or "") or None

    return best_id if best_score >= 1.5 else None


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
    result = await session.execute(stmt)
    target = result.scalar_one_or_none()
    if not target:
        return None

    actor_id = source_note.created_by or source_note.user_id
    if target.space_id is not None:
        if not actor_id:
            return None
        member = (
            await session.execute(
                select(SpaceMember.id).where(
                    SpaceMember.space_id == target.space_id,
                    SpaceMember.user_id == actor_id,
                )
            )
        ).scalar_one_or_none()
        return target if member else None

    target_owner = target.created_by or target.user_id
    if actor_id and target_owner and target_owner != actor_id:
        return None
    return target


async def _merge_into_target_note(
    session: AsyncSession,
    source_note: Note,
    target_note: Note,
    ai_result: dict[str, Any],
) -> Note:
    actor_id = source_note.created_by or source_note.user_id
    addition_transcript = str(ai_result.get("raw_transcript") or source_note.raw_transcript or "").strip()
    if addition_transcript:
        base_transcript = (target_note.raw_transcript or "").strip()
        target_note.raw_transcript = (
            f"{base_transcript}\n\n{addition_transcript}" if base_transcript else addition_transcript
        )

    addition_summary = str(ai_result.get("summary") or "").strip()
    if addition_summary:
        base_summary = (target_note.summary or "").strip()
        if not base_summary or base_summary.startswith("Сохранено на сервере"):
            target_note.summary = addition_summary
        elif addition_summary not in base_summary:
            target_note.summary = f"{base_summary}\n{addition_summary}"

    stamped_incoming = _stamp_action_items(ai_result.get("action_items"), actor_id)
    target_note.action_items = _merge_dict_items(
        target_note.action_items,
        stamped_incoming,
        limit=12,
    )
    target_note.tags = _merge_tags(target_note.tags, ai_result.get("tags"), limit=8)
    if ai_result.get("due_at") is not None and target_note.due_at is None:
        target_note.due_at = ai_result["due_at"]
    target_note.updated_by = actor_id
    target_note.status = NoteStatus.structured.value
    target_note.error_message = None
    record_note_activity(
        session,
        target_note.id,
        actor_id,
        "append",
        details=addition_summary or addition_transcript[:160],
    )

    if target_note.merge_candidate_note_id == source_note.id:
        target_note.merge_candidate_note_id = None

    if source_note.audio_path and os.path.isfile(source_note.audio_path):
        try:
            os.remove(source_note.audio_path)
        except OSError:
            logger.warning("Failed to remove merged source audio %s", source_note.audio_path)

    await session.delete(source_note)
    await session.commit()
    await session.refresh(target_note)
    return target_note


async def transcribe_note(
    session: AsyncSession,
    note: Note,
    audio_bytes: bytes | None = None,
    audio_mime: str | None = None,
) -> Note:
    """Step 1: Transcribe note audio via Sber SaluteSpeech and save raw_transcript."""
    try:
        raw_bytes = audio_bytes
        if raw_bytes is None and note.audio_path and os.path.isfile(note.audio_path):
            async with aiofiles.open(note.audio_path, "rb") as f:
                raw_bytes = await f.read()

        if raw_bytes is None:
            raise FileNotFoundError(f"Аудиофайл для заметки {note.id} не найден на сервере")

        transcript = await transcribe_audio_with_ai(
            audio_bytes=raw_bytes,
            filename=os.path.basename(note.audio_path or "") or "note.webm",
            content_type=audio_mime,
        )
        note.raw_transcript = transcript
        note.summary = transcript[:200]
        note.status = NoteStatus.transcribed.value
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
        logger.exception("Failed transcribing note %s", note.id)
        return note


async def structure_note(
    session: AsyncSession,
    note: Note,
    allow_merge: bool = True,
    user_timezone: str | None = None,
    hint_kind: str | None = None,
) -> Note:
    """Step 2: Structure note.raw_transcript via Sber GigaChat-3-Ultra."""
    try:
        if not (note.raw_transcript or "").strip():
            raise ValueError("Нет текста расшифровки для структурирования")

        actor_id = note.created_by or note.user_id
        custom_instructions = await _load_custom_instructions(session, actor_id)
        existing_notes = (
            await _load_existing_notes_context(session, actor_id, note.id, space_id=note.space_id)
            if allow_merge
            else []
        )
        available_spaces = (
            await _load_available_spaces(session, actor_id)
            if note.space_id is None
            else []
        )
        dynamic_context = await retrieve_relevant_user_context(
            session,
            note.raw_transcript or "",
            actor_id,
            space_id=note.space_id,
            top_k=5,
        )

        resolved_hint = hint_kind if hint_kind in {"task", "idea"} else None
        ai_result = await structure_text_with_ai(
            note.raw_transcript or "",
            note.tags or [],
            custom_instructions=custom_instructions,
            existing_notes=existing_notes,
            available_spaces=available_spaces,
            dynamic_context=dynamic_context,
            user_timezone=user_timezone,
            hint_kind=resolved_hint,
        )

        merge_candidate_id: UUID | None = None
        if allow_merge:
            target_note = await _find_merge_target(
                session,
                note,
                ai_result.get("target_note_id"),
            )
            if target_note is None:
                fallback_target_id = _fallback_match_merge_target(
                    note.raw_transcript or "",
                    existing_notes,
                )
                if fallback_target_id:
                    target_note = await _find_merge_target(session, note, fallback_target_id)
            if target_note is not None:
                merge_candidate_id = target_note.id

        routed_space_id = ai_result.get("target_space_id")
        if note.space_id is None and routed_space_id:
            allowed_space_ids = {sp["id"] for sp in available_spaces}
            if routed_space_id in allowed_space_ids:
                note.space_id = UUID(routed_space_id)

        note.title = ai_result["title"]
        note.summary = ai_result["summary"]
        note.action_items = _stamp_action_items(ai_result["action_items"], actor_id)
        note.ai_questions = ai_result.get("ai_questions") or []
        note.tags = ai_result["tags"]
        note.kind = ai_result.get("kind") or "note"
        note.merge_candidate_note_id = merge_candidate_id
        note.due_at = ai_result.get("due_at")
        note.updated_by = actor_id
        note.status = NoteStatus.structured.value
        note.error_message = None
        await session.commit()
        await session.refresh(note)
        await extract_and_update_user_context(session, note, actor_id)
        return note
    except Exception as exc:
        await session.rollback()
        note.status = NoteStatus.failed.value
        note.error_message = str(exc)[:500]
        await session.commit()
        await session.refresh(note)
        logger.exception("Failed structuring note %s", note.id)
        return note


async def process_audio_note_direct(
    session: AsyncSession,
    note: Note,
    audio_bytes: bytes | None = None,
    audio_mime: str | None = None,
    allow_merge: bool = True,
    user_timezone: str | None = None,
    hint_kind: str | None = None,
) -> Note:
    """Single-call audio transcription + structuring (used when AI_PROVIDER=gemini)."""
    try:
        raw_bytes = audio_bytes
        if raw_bytes is None and note.audio_path and os.path.isfile(note.audio_path):
            async with aiofiles.open(note.audio_path, "rb") as f:
                raw_bytes = await f.read()

        if raw_bytes is None:
            raise FileNotFoundError(f"Аудиофайл для заметки {note.id} не найден на сервере")

        actor_id = note.created_by or note.user_id
        custom_instructions = await _load_custom_instructions(session, actor_id)
        existing_notes = (
            await _load_existing_notes_context(session, actor_id, note.id, space_id=note.space_id)
            if allow_merge
            else []
        )
        available_spaces = (
            await _load_available_spaces(session, actor_id)
            if note.space_id is None
            else []
        )

        resolved_hint = hint_kind if hint_kind in {"task", "idea"} else None
        ai_result = await process_audio_with_ai(
            audio_bytes=raw_bytes,
            filename=os.path.basename(note.audio_path or "") or "note.webm",
            content_type=audio_mime,
            existing_tags=note.tags or [],
            custom_instructions=custom_instructions,
            existing_notes=existing_notes,
            available_spaces=available_spaces,
            dynamic_context=None,
            user_timezone=user_timezone,
            hint_kind=resolved_hint,
        )

        merge_candidate_id: UUID | None = None
        if allow_merge:
            target_note = await _find_merge_target(
                session,
                note,
                ai_result.get("target_note_id"),
            )
            if target_note is None:
                fallback_target_id = _fallback_match_merge_target(
                    str(ai_result.get("raw_transcript") or note.raw_transcript or ""),
                    existing_notes,
                )
                if fallback_target_id:
                    target_note = await _find_merge_target(session, note, fallback_target_id)
            if target_note is not None:
                merge_candidate_id = target_note.id

        routed_space_id = ai_result.get("target_space_id")
        if note.space_id is None and routed_space_id:
            allowed_space_ids = {sp["id"] for sp in available_spaces}
            if routed_space_id in allowed_space_ids:
                note.space_id = UUID(routed_space_id)

        if ai_result.get("raw_transcript"):
            note.raw_transcript = ai_result["raw_transcript"]
        note.title = ai_result["title"]
        note.summary = ai_result["summary"]
        note.action_items = _stamp_action_items(ai_result["action_items"], actor_id)
        note.ai_questions = ai_result.get("ai_questions") or []
        note.tags = ai_result["tags"]
        note.kind = ai_result.get("kind") or "note"
        note.merge_candidate_note_id = merge_candidate_id
        note.due_at = ai_result.get("due_at")
        note.updated_by = actor_id
        note.status = NoteStatus.structured.value
        note.error_message = None
        await session.commit()
        await session.refresh(note)
        await extract_and_update_user_context(session, note, actor_id)
        return note
    except Exception as exc:
        await session.rollback()
        note.status = NoteStatus.failed.value
        note.error_message = str(exc)[:500]
        await session.commit()
        await session.refresh(note)
        logger.exception("Failed direct audio processing for note %s", note.id)
        return note


async def process_note(
    session: AsyncSession,
    note: Note,
    audio_bytes: bytes | None = None,
    audio_mime: str | None = None,
    allow_merge: bool = True,
    user_timezone: str | None = None,
) -> Note:
    if note.audio_path and not (note.raw_transcript or "").strip():
        note = await transcribe_note(session, note, audio_bytes=audio_bytes, audio_mime=audio_mime)
        if note.status == NoteStatus.failed.value:
            return note
    if (note.raw_transcript or "").strip():
        note = await structure_note(session, note, allow_merge=allow_merge, user_timezone=user_timezone)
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
