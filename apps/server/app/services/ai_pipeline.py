"""AI pipeline for PoPoLochkam: Gemini 3.5 Flash-Lite primary + Groq fallback."""

import base64
import json
import logging
import mimetypes
import os
import re
from typing import Any
from uuid import UUID, uuid4

import httpx

logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
GROQ_API_BASE = "https://api.groq.com/openai/v1"

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GROQ_STT_MODEL = "whisper-large-v3-turbo"
DEFAULT_GROQ_LLM_MODEL = "llama-3.3-70b-versatile"

SYSTEM_PROMPT = (
    "[SYSTEM_SCHEMA_AND_RULES]\n"
    "Ты — ассистент приложения «По полочкам», который превращает голосовые и текстовые заметки "
    "в структурированные карточки Second Brain на русском языке.\n"
    "Отвечай строго валидным JSON без markdown-обёрток.\n"
    "Правила для title и summary:\n"
    "- Пиши от первого лица (от лица автора заметки) или в лаконичной форме собственных мыслей/задач автора.\n"
    "- ЗАПРЕЩЕНО писать от третьего лица («У пользователя...», «Пользователь хочет...», «Автор отмечает...»).\n"
    "- Сохраняй живой смысл и намерение автора, делая формулировки грамотными и структурированными.\n"
    "Правила для поля ai_questions:\n"
    "- Это НЕ уточняющие вопросы ассистента, а 0–3 готовых к копированию запроса (промпта) "
    "ОТ ЛИЦА ПОЛЬЗОВАТЕЛЯ к внешнему AI-ассистенту, которые сразу помогают продвинуться по заметке "
    "(например: написать черновик письма/претензии, составить план действий, чек-лист, разобрать варианты).\n"
    "- ЗАПРЕЩЕНО писать вопросы от лица ассистента («Какой...?», «Когда...?», «Сколько...?»).\n"
    "- Если в заметке не хватает конкретных деталей, встраивай их прямо в текст запроса "
    "как плейсхолдер вида [вписать: ...].\n"
    "- Учитывай персональные инструкции пользователя из блока [USER_PROFILE_INSTRUCTIONS], "
    "чтобы подставлять релевантный контекст без лишних плейсхолдеров.\n"
    "- Если заметка — простое бытовое действие, где диалог с AI не нужен, верни пустой массив [].\n"
    "Правила для поля target_note_id:\n"
    "- Если в блоке [EXISTING_NOTES] есть заметка и пользователь ЯВНО просит дополнить/дописать именно её "
    "(например: «Добавь в заметку про...», «Допиши к списку покупок...»), верни её id в target_note_id.\n"
    "- Во всех остальных случаях или при малейшем сомнении возвращай target_note_id: null."
)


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


def _normalize_ai_questions(raw_questions: Any) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    if not isinstance(raw_questions, list):
        return questions
    for entry in raw_questions[:3]:
        if isinstance(entry, str):
            text = entry.strip()
            resolved = False
        elif isinstance(entry, dict):
            text = str(entry.get("text") or "").strip()
            resolved = bool(entry.get("resolved", False))
        else:
            continue
        if text:
            questions.append({"id": f"q-{uuid4().hex[:8]}", "text": text, "resolved": resolved})
    return questions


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
        "ai_questions": _normalize_ai_questions(data.get("ai_questions")),
        "tags": _normalize_tags(data.get("tags"), existing_tags=existing_tags),
        "target_note_id": _normalize_target_note_id(data.get("target_note_id")),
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
    return (
        f"{existing_block}"
        "[NOTE_INPUT]\n"
        f"{tags_hint}"
        "Проанализируй заметку и верни JSON со следующими полями:\n"
        '- "target_note_id": UUID существующей заметки из [EXISTING_NOTES], если пользователь явно просит дополнить именно её, иначе null\n'
        '- "title": короткий заголовок до 60 символов от лица автора заметки\n'
        '- "summary": ёмкое резюме сути (1-3 предложения) от лица автора (без «У пользователя...»)\n'
        '- "action_items": массив строк с конкретными следующими шагами/задачами (пустой массив, если задач нет)\n'
        '- "ai_questions": 0-3 готовых к копированию запроса от лица пользователя к AI-ассистенту '
        '(черновик, план, разбор вариантов; недостающие данные в виде [вписать: ...]; '
        'запрещены уточняющие вопросы «Какой/Когда/Сколько»; пустой массив [], если диалог с AI не нужен)\n'
        '- "tags": 1-4 коротких тега в нижнем регистре без # (например: ["работа", "идея", "дом", "покупки", "разработка"])\n\n'
        f"Текст заметки:\n{transcript}"
    )


def _build_audio_prompt(
    existing_tags: list[str] | None = None,
    existing_notes: list[dict[str, Any]] | None = None,
) -> str:
    tags_hint = f"Текущие теги пользователя: {', '.join(existing_tags)}.\n" if existing_tags else ""
    existing_block = _format_existing_notes_block(existing_notes)
    return (
        f"{existing_block}"
        "[NOTE_INPUT]\n"
        f"{tags_hint}"
        "Расшифруй аудиозапись дословно на языке оригинала (обычно русский) и структурируй заметку. "
        "Верни строго JSON со следующими полями:\n"
        '- "target_note_id": UUID существующей заметки из [EXISTING_NOTES], если пользователь явно просит дополнить именно её, иначе null\n'
        '- "raw_transcript": точная текстовая расшифровка речи\n'
        '- "title": короткий заголовок до 60 символов от лица автора заметки\n'
        '- "summary": ёмкое резюме сути (1-3 предложения) от лица автора (без «У пользователя...»)\n'
        '- "action_items": массив строк с конкретными задачами из речи (пустой массив, если задач нет)\n'
        '- "ai_questions": 0-3 готовых к копированию запроса от лица пользователя к AI-ассистенту '
        '(черновик, план, разбор вариантов; недостающие данные в виде [вписать: ...]; '
        'запрещены уточняющие вопросы «Какой/Когда/Сколько»; пустой массив [], если диалог с AI не нужен)\n'
        '- "tags": 1-4 коротких тега в нижнем регистре без # (например: ["работа", "идея", "дом", "покупки", "разработка"])'
    )


def _guess_audio_mime(filename: str | None, content_type: str | None) -> str:
    if content_type and content_type.startswith("audio/"):
        return content_type.split(";")[0].strip()
    if filename:
        guessed, _ = mimetypes.guess_type(filename)
        if guessed and guessed.startswith("audio/"):
            return guessed
        ext = os.path.splitext(filename)[1].lower()
        if ext == ".m4a":
            return "audio/mp4"
        if ext == ".ogg":
            return "audio/ogg"
        if ext == ".wav":
            return "audio/wav"
        if ext == ".mp3":
            return "audio/mpeg"
    return "audio/webm"


def _build_system_prompt(custom_instructions: str | None = None) -> str:
    cleaned = (custom_instructions or "").strip()
    profile_block = cleaned if cleaned else "Не заданы"
    return (
        f"{SYSTEM_PROMPT}\n\n"
        "[USER_PROFILE_INSTRUCTIONS]\n"
        "Персональный контекст и инструкции пользователя (учитывай при расшифровке терминов, "
        f"выборе тегов, постановке задач и генерации готовых запросов ai_questions):\n{profile_block}"
    )


async def _call_gemini_json(
    parts: list[dict[str, Any]],
    api_key: str,
    custom_instructions: str | None = None,
) -> dict[str, Any]:
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    url = f"{GEMINI_API_BASE}/models/{model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": _build_system_prompt(custom_instructions)}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    async with httpx.AsyncClient(timeout=8.5) as client:
        response = await client.post(url, params={"key": api_key}, json=payload)
        response.raise_for_status()
        body = response.json()

    candidates = body.get("candidates") or []
    if not candidates:
        raise ValueError(f"Gemini returned no candidates: {body}")
    text_parts = (candidates[0].get("content") or {}).get("parts") or []
    raw_text = "".join(part.get("text", "") for part in text_parts if isinstance(part, dict))
    if not raw_text.strip():
        raise ValueError("Gemini returned empty text response")
    return _extract_json_object(raw_text)


async def _call_groq_stt(
    audio_bytes: bytes,
    filename: str,
    mime_type: str,
    api_key: str,
) -> str:
    model = os.getenv("GROQ_STT_MODEL", DEFAULT_GROQ_STT_MODEL).strip() or DEFAULT_GROQ_STT_MODEL
    headers = {"Authorization": f"Bearer {api_key}"}
    files = {"file": (filename, audio_bytes, mime_type)}
    data = {"model": model, "language": "ru", "response_format": "json"}
    async with httpx.AsyncClient(timeout=8.5) as client:
        response = await client.post(
            f"{GROQ_API_BASE}/audio/transcriptions",
            headers=headers,
            files=files,
            data=data,
        )
        response.raise_for_status()
        body = response.json()
    transcript = str(body.get("text") or "").strip()
    if not transcript:
        raise ValueError("Groq Whisper returned empty transcript")
    return transcript


async def _call_groq_json(
    prompt: str,
    api_key: str,
    custom_instructions: str | None = None,
) -> dict[str, Any]:
    model = os.getenv("GROQ_LLM_MODEL", DEFAULT_GROQ_LLM_MODEL).strip() or DEFAULT_GROQ_LLM_MODEL
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": _build_system_prompt(custom_instructions)},
            {"role": "user", "content": prompt},
        ],
    }
    async with httpx.AsyncClient(timeout=8.5) as client:
        response = await client.post(
            f"{GROQ_API_BASE}/chat/completions",
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        body = response.json()

    choices = body.get("choices") or []
    if not choices:
        raise ValueError(f"Groq returned no choices: {body}")
    raw_text = str((choices[0].get("message") or {}).get("content") or "")
    if not raw_text.strip():
        raise ValueError("Groq returned empty message content")
    return _extract_json_object(raw_text)


async def structure_text_with_ai(
    transcript: str,
    existing_tags: list[str] | None = None,
    custom_instructions: str | None = None,
    existing_notes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not gemini_key and not groq_key:
        raise RuntimeError("AI API key is missing: set GEMINI_API_KEY or GROQ_API_KEY")

    prompt = _build_text_prompt(
        transcript,
        existing_tags=existing_tags,
        existing_notes=existing_notes,
    )

    if gemini_key:
        try:
            raw = await _call_gemini_json(
                [{"text": prompt}],
                gemini_key,
                custom_instructions=custom_instructions,
            )
            return _normalize_structured_payload(raw, transcript, existing_tags=existing_tags)
        except Exception as exc:
            logger.warning("Gemini text structuring failed, falling back to Groq: %s", exc)
            if not groq_key:
                raise

    raw = await _call_groq_json(prompt, groq_key, custom_instructions=custom_instructions)
    return _normalize_structured_payload(raw, transcript, existing_tags=existing_tags)


async def process_audio_with_ai(
    audio_bytes: bytes,
    filename: str = "note.webm",
    content_type: str | None = None,
    existing_tags: list[str] | None = None,
    custom_instructions: str | None = None,
    existing_notes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not gemini_key and not groq_key:
        raise RuntimeError("AI API key is missing: set GEMINI_API_KEY or GROQ_API_KEY")

    mime_type = _guess_audio_mime(filename, content_type)
    audio_prompt = _build_audio_prompt(
        existing_tags=existing_tags,
        existing_notes=existing_notes,
    )

    if gemini_key:
        try:
            encoded = base64.b64encode(audio_bytes).decode("ascii")
            parts = [
                {"text": audio_prompt},
                {"inlineData": {"mimeType": mime_type, "data": encoded}},
            ]
            raw = await _call_gemini_json(
                parts,
                gemini_key,
                custom_instructions=custom_instructions,
            )
            return _normalize_structured_payload(raw, "", existing_tags=existing_tags)
        except Exception as exc:
            logger.warning("Gemini audio processing failed, falling back to Groq: %s", exc)
            if not groq_key:
                raise

    transcript = await _call_groq_stt(audio_bytes, filename, mime_type, groq_key)
    text_prompt = _build_text_prompt(
        transcript,
        existing_tags=existing_tags,
        existing_notes=existing_notes,
    )
    raw = await _call_groq_json(text_prompt, groq_key, custom_instructions=custom_instructions)
    return _normalize_structured_payload(raw, transcript, existing_tags=existing_tags)
