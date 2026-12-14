"""External capture integrations (Telegram Bot webhook)."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import os
from typing import Any

import aiofiles
import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_db
from ..models import Note, NoteStatus, UserProfile
from ..services.rate_limit import SlidingWindowRateLimiter
from ..services.spaces_service import record_note_activity
from ..worker import structure_note, transcribe_note

logger = logging.getLogger(__name__)
router = APIRouter()
telegram_rate_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
MAX_TELEGRAM_AUDIO_BYTES = int(os.getenv("MAX_AUDIO_UPLOAD_MB", "25")) * 1024 * 1024

DEFAULT_MEDIA_DIR = "/tmp/media" if (os.getenv("VERCEL") or os.getenv("LAYERO")) else "/app/media"
MEDIA_DIR = os.getenv("MEDIA_DIR", DEFAULT_MEDIA_DIR)


async def _send_telegram_reply(chat_id: str, text: str) -> None:
    if not TELEGRAM_BOT_TOKEN:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(url, json={"chat_id": chat_id, "text": text})
    except Exception as exc:
        logger.warning("Failed to send Telegram reply: %s", exc)


async def _download_telegram_file(file_id: str) -> tuple[bytes, str, str | None]:
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")

    async with httpx.AsyncClient(timeout=25.0) as client:
        meta_resp = await client.get(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getFile",
            params={"file_id": file_id},
        )
        meta_resp.raise_for_status()
        file_path = (meta_resp.json().get("result") or {}).get("file_path")
        if not file_path:
            raise RuntimeError("Telegram getFile did not return file_path")

        dl_resp = await client.get(
            f"https://api.telegram.org/file/bot{TELEGRAM_BOT_TOKEN}/{file_path}"
        )
        dl_resp.raise_for_status()
        content = dl_resp.content
        if len(content) > MAX_TELEGRAM_AUDIO_BYTES:
            raise ValueError("Аудиофайл превышает допустимый размер")
        ext = os.path.splitext(file_path)[1] or ".ogg"
        return content, ext, dl_resp.headers.get("content-type")


@router.post("/telegram/webhook")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if TELEGRAM_WEBHOOK_SECRET and x_telegram_bot_api_secret_token != TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Telegram webhook secret",
        )

    update = await request.json()
    message = update.get("message") or update.get("edited_message")
    if not isinstance(message, dict):
        return {"ok": True, "ignored": True}

    chat = message.get("chat") or {}
    chat_id = str(chat.get("id") or "").strip()
    message_id = str(message.get("message_id") or "").strip()
    if not chat_id or not message_id:
        return {"ok": True, "ignored": True}

    text_body = str(message.get("text") or message.get("caption") or "").strip()

    # 1. Привязка аккаунта через /start <token>
    if text_body.startswith("/start"):
        parts = text_body.split(maxsplit=1)
        token = parts[1].strip() if len(parts) > 1 else ""
        if not token:
            await _send_telegram_reply(
                chat_id,
                "Откройте «По полочкам» → Профиль → Telegram и скопируйте команду /start <код> для привязки.",
            )
            return {"ok": True, "linked": False}

        profile = (
            await db.execute(
                select(UserProfile).where(UserProfile.telegram_link_token == token)
            )
        ).scalar_one_or_none()
        if not profile:
            await _send_telegram_reply(
                chat_id,
                "Код привязки не найден или устарел. Сгенерируйте новый код в Профиле.",
            )
            return {"ok": True, "linked": False}

        profile.telegram_chat_id = chat_id
        profile.telegram_link_token = None
        await db.commit()
        await _send_telegram_reply(
            chat_id,
            "Готово! Аккаунт «По полочкам» привязан. Отправляйте сюда текстовые или голосовые заметки.",
        )
        return {"ok": True, "linked": True}

    # 2. Поиск привязанного пользователя
    profile = (
        await db.execute(
            select(UserProfile).where(UserProfile.telegram_chat_id == chat_id)
        )
    ).scalar_one_or_none()
    if not profile:
        await _send_telegram_reply(
            chat_id,
            "Аккаунт ещё не привязан. Зайдите в Профиль в «По полочкам» и отправьте команду /start <код>.",
        )
        return {"ok": True, "linked": False}

    user_id = profile.user_id
    client_id = f"tg-{chat_id}-{message_id}"[:64]

    existing = (
        await db.execute(select(Note).where(Note.client_id == client_id))
    ).scalar_one_or_none()
    if existing:
        return {"ok": True, "note_id": str(existing.id), "duplicate": True}

    if not telegram_rate_limiter.allow(f"tg:{user_id}"):
        await _send_telegram_reply(
            chat_id,
            "Слишком много сообщений подряд. Подождите минуту перед следующей заметкой.",
        )
        return {"ok": False, "rate_limited": True}

    voice = message.get("voice") or message.get("audio")
    if isinstance(voice, dict) and voice.get("file_id"):
        try:
            audio_bytes, ext, content_type = await _download_telegram_file(str(voice["file_id"]))
        except Exception as exc:
            logger.warning("Telegram audio download failed: %s", exc)
            await _send_telegram_reply(chat_id, f"Не удалось загрузить аудио: {exc}")
            return {"ok": False, "error": str(exc)}

        os.makedirs(MEDIA_DIR, exist_ok=True)
        file_path = os.path.join(MEDIA_DIR, f"{client_id}{ext}")
        async with aiofiles.open(file_path, "wb") as out_file:
            await out_file.write(audio_bytes)

        note = Note(
            user_id=user_id,
            created_by=user_id,
            updated_by=user_id,
            client_id=client_id,
            source="telegram",
            recorded_at=datetime.now(timezone.utc),
            duration_sec=voice.get("duration"),
            audio_path=file_path,
            title="Голосовая из Telegram",
            summary="Сохранено из Telegram и ожидает расшифровки.",
            tags=[],
            status=NoteStatus.queued.value,
        )
        db.add(note)
        try:
            await db.flush()
            record_note_activity(db, note.id, user_id, "created", details="Telegram voice")
            await db.commit()
        except IntegrityError:
            await db.rollback()
            return {"ok": True, "duplicate": True}

        await db.refresh(note)
        note = await transcribe_note(db, note, audio_bytes=audio_bytes, audio_mime=content_type)
        if note.status == NoteStatus.transcribed.value:
            note = await structure_note(db, note, allow_merge=True)

        await _send_telegram_reply(chat_id, f"Сохранено на полочку: «{note.title}»")
        return {"ok": True, "note_id": str(note.id), "status": note.status}

    if not text_body:
        return {"ok": True, "ignored": True}

    note = Note(
        user_id=user_id,
        created_by=user_id,
        updated_by=user_id,
        client_id=client_id,
        source="telegram",
        recorded_at=datetime.now(timezone.utc),
        raw_transcript=text_body,
        title=text_body[:64],
        summary="Сохранено из Telegram и ожидает структурирования.",
        tags=[],
        status=NoteStatus.queued.value,
    )
    db.add(note)
    try:
        await db.flush()
        record_note_activity(db, note.id, user_id, "created", details="Telegram text")
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return {"ok": True, "duplicate": True}

    await db.refresh(note)
    note = await structure_note(db, note, allow_merge=True)
    await _send_telegram_reply(chat_id, f"Сохранено на полочку: «{note.title}»")
    return {"ok": True, "note_id": str(note.id), "status": note.status}
