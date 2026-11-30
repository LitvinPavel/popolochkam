import asyncio
import logging
import os
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .deps import AsyncSessionLocal
from .models import Note, NoteStatus

logger = logging.getLogger(__name__)


async def mock_asr(file_path: str) -> str:
    await asyncio.sleep(0.05)
    return f"Расшифровка аудиофайла {os.path.basename(file_path)} (mock ASR)."


async def mock_llm(transcript: str, existing_tags: list[str] | None = None) -> dict:
    await asyncio.sleep(0.05)
    base_tags = list(dict.fromkeys([t for t in (existing_tags or []) if t] + ["mock"]))
    first_sentence = transcript.split(".")[0].strip()[:64] or "Структурированная заметка"
    return {
        "title": first_sentence,
        "summary": transcript[:140],
        "action_items": [
            {"id": f"a-{uuid4().hex[:8]}", "text": "Проверить заметку после обработки", "done": False}
        ],
        "ai_questions": [
            {"id": f"q-{uuid4().hex[:8]}", "text": "Нужно ли уточнить детали по этой мысли?", "resolved": False}
        ],
        "tags": base_tags,
    }


async def process_note(session: AsyncSession, note: Note) -> None:
    try:
        if note.audio_path and not note.raw_transcript:
            note.raw_transcript = await mock_asr(note.audio_path)
            note.status = NoteStatus.transcribed.value
            await session.commit()
            await session.refresh(note)

        if note.raw_transcript:
            llm_result = await mock_llm(note.raw_transcript, note.tags or [])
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
        note.error_message = str(exc)
        await session.commit()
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
