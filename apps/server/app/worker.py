import asyncio
import logging
import os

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


async def process_note(
    session: AsyncSession,
    note: Note,
    audio_bytes: bytes | None = None,
    audio_mime: str | None = None,
) -> None:
    try:
        custom_instructions = await _load_custom_instructions(session, note.user_id)

        if note.audio_path and not note.raw_transcript:
            raw_bytes = audio_bytes
            if raw_bytes is None and os.path.isfile(note.audio_path):
                async with aiofiles.open(note.audio_path, "rb") as f:
                    raw_bytes = await f.read()

            if raw_bytes is None:
                raise FileNotFoundError(f"Audio file not available for note {note.id}")

            result = await process_audio_with_ai(
                audio_bytes=raw_bytes,
                filename=os.path.basename(note.audio_path) or "note.webm",
                content_type=audio_mime,
                existing_tags=note.tags or [],
                custom_instructions=custom_instructions,
            )
            note.raw_transcript = result["raw_transcript"]
            note.title = result["title"]
            note.summary = result["summary"]
            note.action_items = result["action_items"]
            note.ai_questions = result["ai_questions"]
            note.tags = result["tags"]
            note.status = NoteStatus.structured.value
            note.error_message = None
            await session.commit()
            await session.refresh(note)
            return

        if note.raw_transcript:
            llm_result = await structure_text_with_ai(
                note.raw_transcript,
                note.tags or [],
                custom_instructions=custom_instructions,
            )
            note.title = llm_result["title"]
            note.summary = llm_result["summary"]
            note.action_items = llm_result["action_items"]
            note.ai_questions = llm_result["ai_questions"]
            note.tags = llm_result["tags"]
            note.status = NoteStatus.structured.value
            note.error_message = None
            await session.commit()
            await session.refresh(note)
    except Exception as exc:
        await session.rollback()
        note.status = NoteStatus.failed.value
        note.error_message = str(exc)[:500]
        await session.commit()
        await session.refresh(note)
        logger.exception("Failed processing note %s", note.id)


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
