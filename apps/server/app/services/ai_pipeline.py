"""AI pipeline for PoPoLochkam: Sber SaluteSpeech (STT) + Sber GigaChat-2-Max (LLM)."""

import asyncio
from datetime import datetime, timezone
import json
import logging
import mimetypes
import os
import re
import shutil
import subprocess
import time
from typing import Any
from uuid import UUID, uuid4

import httpx

logger = logging.getLogger(__name__)

SBER_OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
SALUTE_RECOGNIZE_URL = "https://smartspeech.sber.ru/rest/v1/speech:recognize"
GIGACHAT_CHAT_URL = "https://gigachat.devices.sberbank.ru/api/v1/chat/completions"

DEFAULT_GIGACHAT_MODEL = "GigaChat-2-Max"
DEFAULT_GIGACHAT_SCOPE = "GIGACHAT_API_PERS"
DEFAULT_SALUTE_SCOPE = "SALUTE_SPEECH_PERS"

# In-memory OAuth token cache keyed by (auth_key, scope) -> (access_token, expires_at_monotonic)
_oauth_cache: dict[tuple[str, str], tuple[str, float]] = {}

SYSTEM_PROMPT = (
    "[SYSTEM_SCHEMA_AND_RULES]\n"
    "Ты — ассистент приложения «По полочкам», который превращает голосовые и текстовые заметки "
    "в структурированные карточки Second Brain на русском языке.\n"
    "Отвечай строго валидным JSON без markdown-обёрток.\n"
    "Правила для title и summary:\n"
    "- Пиши от первого лица (от лица автора заметки) или в лаконичной форме собственных мыслей/задач автора.\n"
    "- ЗАПРЕЩЕНО писать от третьего лица («У пользователя...», «Пользователь хочет...», «Автор отмечает...»).\n"
    "- Сохраняй живой смысл и намерение автора, делая формулировки грамотными и структурированными.\n"
    "Правила для поля due_at:\n"
    "- Если в заметке упоминается конкретная дата или время для встречи, события или напоминания "
    "(например: «завтра в 15:00», «в пятницу утром», «25 декабря в 10:30»), верни ISO 8601 timestamp "
    "с часовым поясом (ориентируйся на [CURRENT_TIME]). Иначе верни null.\n"
    "Правила для поля target_note_id:\n"
    "- Если в блоке [EXISTING_NOTES] есть заметка и пользователь ЯВНО просит дополнить/дописать именно её "
    "(например: «Добавь в заметку про...», «Допиши к списку покупок...»), верни её UUID в target_note_id.\n"
    "- Во всех остальных случаях или при малейшем сомнении возвращай target_note_id: null."
)


def _get_sber_ssl_verify() -> bool | str:
    ca_bundle = (os.getenv("SBER_CA_BUNDLE") or os.getenv("RUSSIAN_CA_PATH") or "").strip()
    if ca_bundle and os.path.isfile(ca_bundle):
        return ca_bundle
    raw_verify = (os.getenv("SBER_VERIFY_SSL") or "false").strip().lower()
    return raw_verify in {"1", "true", "yes"}


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if match:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
    raise ValueError("AI response is not a valid JSON object")


def _normalize_tags(raw_tags: Any, existing_tags: list[str] | None = None) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for candidate in [*(existing_tags or []), *(raw_tags if isinstance(raw_tags, list) else [])]:
        if not isinstance(candidate, str):
            continue
        cleaned = candidate.strip().lstrip("#").lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            merged.append(cleaned)
    return merged[:6]


def _normalize_action_items(raw_items: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not isinstance(raw_items, list):
        return items
    for entry in raw_items[:8]:
        if isinstance(entry, str):
            text = entry.strip()
            done = False
        elif isinstance(entry, dict):
            text = str(entry.get("text") or "").strip()
            done = bool(entry.get("done", False))
        else:
            continue
        if text:
            items.append({"id": f"a-{uuid4().hex[:8]}", "text": text, "done": done})
    return items


def _normalize_target_note_id(raw_target: Any) -> str | None:
    if not isinstance(raw_target, str):
        return None
    cleaned = raw_target.strip()
    if not cleaned or cleaned.lower() in {"null", "none"}:
        return None
    try:
        return str(UUID(cleaned))
    except ValueError:
        return None


def _normalize_due_at(raw_due_at: Any) -> datetime | None:
    if not isinstance(raw_due_at, str):
        return None
    cleaned = raw_due_at.strip()
    if not cleaned or cleaned.lower() in {"null", "none"}:
        return None
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _normalize_structured_payload(
    data: dict[str, Any],
    fallback_transcript: str,
    existing_tags: list[str] | None = None,
) -> dict[str, Any]:
    transcript = str(data.get("raw_transcript") or fallback_transcript or "").strip()
    title = str(data.get("title") or "").strip()[:255]
    if not title:
        title = (transcript.split(".")[0].strip() if transcript else "")[:64] or "Заметка"
    summary = str(data.get("summary") or "").strip()
    if not summary:
        summary = transcript[:200] if transcript else title

    return {
        "raw_transcript": transcript,
        "title": title,
        "summary": summary,
        "action_items": _normalize_action_items(data.get("action_items")),
        "ai_questions": [],
        "tags": _normalize_tags(data.get("tags"), existing_tags=existing_tags),
        "target_note_id": _normalize_target_note_id(data.get("target_note_id")),
        "due_at": _normalize_due_at(data.get("due_at")),
    }


def _format_existing_notes_block(existing_notes: list[dict[str, Any]] | None) -> str:
    if not existing_notes:
        return "[EXISTING_NOTES]\nНет\n\n"
    lines = ["[EXISTING_NOTES]"]
    for item in existing_notes[:20]:
        note_id = str(item.get("id") or "").strip()
        title = str(item.get("title") or "").strip()
        tags = ", ".join(str(t) for t in (item.get("tags") or []) if t)
        date = str(item.get("date") or "").strip()
        lines.append(f'- id="{note_id}" | title="{title}" | tags=[{tags}] | date="{date}"')
    return "\n".join(lines) + "\n\n"


def _build_text_prompt(
    transcript: str,
    existing_tags: list[str] | None = None,
    existing_notes: list[dict[str, Any]] | None = None,
) -> str:
    tags_hint = f"Текущие теги пользователя: {', '.join(existing_tags)}.\n" if existing_tags else ""
    existing_block = _format_existing_notes_block(existing_notes)
    now_iso = datetime.now(timezone.utc).isoformat()
    return (
        f"[CURRENT_TIME]\n{now_iso}\n\n"
        f"{existing_block}"
        "[NOTE_INPUT]\n"
        f"{tags_hint}"
        "Проанализируй заметку и верни JSON со следующими полями:\n"
        '- "target_note_id": UUID существующей заметки из [EXISTING_NOTES], если пользователь явно просит дополнить именно её, иначе null\n'
        '- "title": короткий заголовок до 60 символов от лица автора заметки\n'
        '- "summary": ёмкое резюме сути (1-3 предложения) от лица автора (без «У пользователя...»)\n'
        '- "action_items": массив строк с конкретными следующими шагами/пунктами списка (пустой массив, если нет)\n'
        '- "due_at": ISO 8601 дата и время события/напоминания, если указано, иначе null\n'
        '- "tags": 1-4 коротких тега в нижнем регистре без # (например: ["работа", "идея", "дом", "покупки", "разработка"])\n\n'
        f"Текст заметки:\n{transcript}"
    )


def _build_system_prompt(custom_instructions: str | None = None) -> str:
    cleaned = (custom_instructions or "").strip()
    profile_block = cleaned if cleaned else "Не заданы"
    return (
        f"{SYSTEM_PROMPT}\n\n"
        "[USER_PROFILE_INSTRUCTIONS]\n"
        "Персональный контекст и инструкции пользователя (учитывай при разборе терминов, "
        f"выборе тегов и постановке задач):\n{profile_block}"
    )


async def _get_sber_oauth_token(auth_key: str, scope: str) -> str:
    cache_key = (auth_key, scope)
    now = time.monotonic()
    cached = _oauth_cache.get(cache_key)
    if cached and cached[1] > now + 60:
        return cached[0]

    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "RqUID": str(uuid4()),
        "Authorization": f"Basic {auth_key}",
    }
    async with httpx.AsyncClient(timeout=15.0, verify=_get_sber_ssl_verify()) as client:
        response = await client.post(
            SBER_OAUTH_URL,
            headers=headers,
            data={"scope": scope},
        )
        response.raise_for_status()
        body = response.json()

    access_token = str(body.get("access_token") or "").strip()
    if not access_token:
        raise RuntimeError(f"Sber OAuth returned no access_token for scope {scope}")

    expires_at_ms = body.get("expires_at")
    if isinstance(expires_at_ms, (int, float)) and expires_at_ms > 1_000_000_000_000:
        ttl_sec = max(60.0, (expires_at_ms / 1000.0) - time.time())
    else:
        ttl_sec = 25 * 60.0
    _oauth_cache[cache_key] = (access_token, now + ttl_sec)
    return access_token


def _guess_audio_mime(filename: str | None, content_type: str | None) -> str:
    if content_type and content_type.startswith("audio/"):
        return content_type.split(";")[0].strip().lower()
    if filename:
        guessed, _ = mimetypes.guess_type(filename)
        if guessed and guessed.startswith("audio/"):
            return guessed.lower()
        ext = os.path.splitext(filename)[1].lower()
        if ext in {".ogg", ".opus"}:
            return "audio/ogg"
        if ext == ".m4a":
            return "audio/mp4"
        if ext == ".wav":
            return "audio/wav"
        if ext == ".mp3":
            return "audio/mpeg"
        if ext == ".flac":
            return "audio/flac"
    return "audio/webm"


def _find_ffmpeg_executable() -> str | None:
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _convert_to_pcm_s16le(audio_bytes: bytes) -> bytes:
    ffmpeg_bin = _find_ffmpeg_executable()
    if not ffmpeg_bin:
        raise RuntimeError(
            "Для конвертации аудио в формат SaluteSpeech (PCM 16kHz) требуется ffmpeg"
        )
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            "pipe:0",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "s16le",
            "-acodec",
            "pcm_s16le",
            "pipe:1",
        ],
        input=audio_bytes,
        capture_output=True,
        check=False,
        timeout=30,
    )
    if proc.returncode != 0 or not proc.stdout:
        err = proc.stderr.decode("utf-8", errors="ignore").strip()
        raise RuntimeError(f"Ошибка конвертации аудио через ffmpeg: {err or 'empty output'}")
    return proc.stdout


async def _prepare_salute_audio(
    audio_bytes: bytes,
    filename: str | None,
    content_type: str | None,
) -> tuple[bytes, str]:
    mime = _guess_audio_mime(filename, content_type)
    if mime in {"audio/ogg", "application/ogg"}:
        return audio_bytes, "audio/ogg;codecs=opus"
    if mime == "audio/mpeg":
        return audio_bytes, "audio/mpeg"
    if mime == "audio/flac":
        return audio_bytes, "audio/flac"

    pcm_bytes = await asyncio.to_thread(_convert_to_pcm_s16le, audio_bytes)
    return pcm_bytes, "audio/x-pcm;bit=16;rate=16000"


async def transcribe_audio_with_ai(
    audio_bytes: bytes,
    filename: str = "note.webm",
    content_type: str | None = None,
) -> str:
    auth_key = (
        os.getenv("SALUTESPEECH_AUTH_KEY")
        or os.getenv("SBER_SALUTE_AUTH_KEY")
        or ""
    ).strip()
    if not auth_key:
        raise RuntimeError(
            "Не задан ключ SaluteSpeech: установите переменную окружения SALUTESPEECH_AUTH_KEY"
        )

    scope = (os.getenv("SALUTESPEECH_SCOPE") or DEFAULT_SALUTE_SCOPE).strip() or DEFAULT_SALUTE_SCOPE
    payload_bytes, salute_content_type = await _prepare_salute_audio(
        audio_bytes, filename, content_type
    )

    access_token = await _get_sber_oauth_token(auth_key, scope)
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": salute_content_type,
        "Accept": "application/json",
    }
    params = {
        "language": os.getenv("SALUTESPEECH_LANGUAGE", "ru-RU").strip() or "ru-RU",
        "enable_profanity_filter": "false",
    }

    async with httpx.AsyncClient(timeout=30.0, verify=_get_sber_ssl_verify()) as client:
        response = await client.post(
            SALUTE_RECOGNIZE_URL,
            headers=headers,
            params=params,
            content=payload_bytes,
        )
        if response.status_code == 401:
            _oauth_cache.pop((auth_key, scope), None)
            access_token = await _get_sber_oauth_token(auth_key, scope)
            headers["Authorization"] = f"Bearer {access_token}"
            response = await client.post(
                SALUTE_RECOGNIZE_URL,
                headers=headers,
                params=params,
                content=payload_bytes,
            )
        response.raise_for_status()
        body = response.json()

    raw_result = body.get("result")
    if isinstance(raw_result, list):
        transcript = " ".join(str(part).strip() for part in raw_result if str(part).strip()).strip()
    elif isinstance(raw_result, str):
        transcript = raw_result.strip()
    else:
        transcript = str(body.get("text") or "").strip()

    if not transcript:
        raise ValueError("SaluteSpeech вернул пустую расшифровку")
    return transcript


async def _call_gigachat_json(
    prompt: str,
    auth_key: str,
    custom_instructions: str | None = None,
) -> dict[str, Any]:
    scope = (os.getenv("GIGACHAT_SCOPE") or DEFAULT_GIGACHAT_SCOPE).strip() or DEFAULT_GIGACHAT_SCOPE
    model = (os.getenv("GIGACHAT_MODEL") or DEFAULT_GIGACHAT_MODEL).strip() or DEFAULT_GIGACHAT_MODEL

    access_token = await _get_sber_oauth_token(auth_key, scope)
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    payload = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": _build_system_prompt(custom_instructions)},
            {"role": "user", "content": prompt},
        ],
    }

    async with httpx.AsyncClient(timeout=30.0, verify=_get_sber_ssl_verify()) as client:
        response = await client.post(GIGACHAT_CHAT_URL, headers=headers, json=payload)
        if response.status_code == 401:
            _oauth_cache.pop((auth_key, scope), None)
            access_token = await _get_sber_oauth_token(auth_key, scope)
            headers["Authorization"] = f"Bearer {access_token}"
            response = await client.post(GIGACHAT_CHAT_URL, headers=headers, json=payload)
        response.raise_for_status()
        body = response.json()

    choices = body.get("choices") or []
    if not choices:
        raise ValueError(f"GigaChat returned no choices: {body}")
    raw_text = str((choices[0].get("message") or {}).get("content") or "")
    if not raw_text.strip():
        raise ValueError("GigaChat returned empty message content")
    return _extract_json_object(raw_text)


async def structure_text_with_ai(
    transcript: str,
    existing_tags: list[str] | None = None,
    custom_instructions: str | None = None,
    existing_notes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    auth_key = (
        os.getenv("GIGACHAT_AUTH_KEY")
        or os.getenv("SBER_GIGACHAT_AUTH_KEY")
        or ""
    ).strip()
    if not auth_key:
        raise RuntimeError(
            "Не задан ключ GigaChat: установите переменную окружения GIGACHAT_AUTH_KEY"
        )

    prompt = _build_text_prompt(
        transcript,
        existing_tags=existing_tags,
        existing_notes=existing_notes,
    )
    raw = await _call_gigachat_json(
        prompt,
        auth_key,
        custom_instructions=custom_instructions,
    )
    return _normalize_structured_payload(raw, transcript, existing_tags=existing_tags)


async def process_audio_with_ai(
    audio_bytes: bytes,
    filename: str = "note.webm",
    content_type: str | None = None,
    existing_tags: list[str] | None = None,
    custom_instructions: str | None = None,
    existing_notes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    transcript = await transcribe_audio_with_ai(
        audio_bytes=audio_bytes,
        filename=filename,
        content_type=content_type,
    )
    return await structure_text_with_ai(
        transcript=transcript,
        existing_tags=existing_tags,
        custom_instructions=custom_instructions,
        existing_notes=existing_notes,
    )
