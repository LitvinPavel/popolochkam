"""AI pipeline for PoPoLochkam: configurable Gemini (native audio + LLM) or Yandex SpeechKit + GigaChat."""

import asyncio
import base64
from datetime import datetime, timedelta, timezone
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
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .ai_usage_service import record_ai_usage

logger = logging.getLogger(__name__)

SBER_OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
YANDEX_STT_URL = "https://stt.api.cloud.yandex.net/speech/v1/stt:recognize"
GIGACHAT_CHAT_URL = "https://api.giga.chat/v1/chat/completions"
DEFAULT_GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
DEFAULT_GEMINI_FALLBACK_MODEL = "gemini-3.8-flash"
DEFAULT_GEMINI_FALLBACK_MODELS = ("gemini-3.8-flash", "gemini-3.5-flash-lite")
DEFAULT_GEMINI_TTS_MODEL = "gemini-3.8-flash-lite-tts"
DEFAULT_GEMINI_TTS_FALLBACK_MODEL = "gemini-3.8-flash-tts"
DEFAULT_GEMINI_TTS_VOICE = "Capella"
_GEMINI_FALLBACK_STATUS_CODES = {404, 429, 500, 502, 503, 504}

DEFAULT_GIGACHAT_MODEL = "GigaChat-3-Ultra"
DEFAULT_GIGACHAT_SCOPE = "GIGACHAT_API_PERS"
DEFAULT_GIGACHAT_TEMPERATURE = 0.05
DEFAULT_GIGACHAT_MAX_TOKENS = 850
MAX_EXISTING_TAGS_IN_PROMPT = 20
MAX_CUSTOM_INSTRUCTIONS_CHARS = 2000
MAX_TRANSCRIPT_CHARS = 12000

YANDEX_PCM_SAMPLE_RATE = 16_000
YANDEX_PCM_BYTES_PER_SEC = YANDEX_PCM_SAMPLE_RATE * 2  # mono, s16le (2 bytes/sample)
YANDEX_CHUNK_DURATION_SEC = 29
YANDEX_CHUNK_MAX_BYTES = YANDEX_CHUNK_DURATION_SEC * YANDEX_PCM_BYTES_PER_SEC  # 928 KB < 1 MB
YANDEX_MIN_TAIL_BYTES = 3_200  # 0.1s
YANDEX_MAX_CONCURRENT_CHUNKS = 3

# In-memory OAuth token cache keyed by (auth_key, scope) -> (access_token, expires_at_monotonic)
_oauth_cache: dict[tuple[str, str], tuple[str, float]] = {}

SYSTEM_PROMPT = (
    "[SYSTEM_SCHEMA_AND_RULES]\n"
    "Ты — умный личный ассистент приложения «По полочкам». К тебе приходят живые голосовые и текстовые заметки "
    "на русском языке (часто после распознавания речи — без знаков препинания, с маленькой буквы и сбивчивым разговорным порядком слов).\n"
    "Отвечай строго валидным JSON без markdown-обёрток.\n\n"
    "ГЛАВНЫЙ ПРИНЦИП (2 ШАГА):\n"
    "1. Сначала в поле \"interpretation\" мысленно переведи поток речи на нормальный человеческий русский: "
    "восстанови границы предложений, знаки препинания, заглавные буквы в именах и реальный бытовой смысл — кто, что, чьё и зачем имел в виду. "
    "В разговорной речи уточнения и определения часто улетают в конец фразы — связывай слова по смыслу и грамматическому согласованию (род, число, падеж), а не по соседству.\n"
    "   - Пример: «Нужно забрать комбинезон из ремонта катин» -> Катин (муж. р.) относится к комбинезону, а не к ремонту -> «Забрать Катин комбинезон из ремонта» (не «из ремонта Кати»).\n"
    "   - Пример: «купить корм в зоомагазине для кота сухой» -> «Купить сухой корм для кота в зоомагазине».\n"
    "   - Пример: «не забудь саше позвонить завтра насчёт ключей» -> «Позвонить Саше завтра насчёт ключей».\n"
    "2. Затем на основе \"interpretation\" аккуратно заполни остальные поля JSON.\n\n"
    "ПРАВИЛА ТОЧНОСТИ И СТИЛЯ:\n"
    "- Опирайся только на факты, имена, даты и действия из заметки — ничего не додумывай.\n"
    "- [USER_PROFILE_INSTRUCTIONS] и [DYNAMIC_USER_CONTEXT] используй только для понимания терминов, людей, проектов и тегов; не копируй оттуда старые дела.\n"
    "- Пиши от первого лица или в форме собственных лаконичных заметок автора. Не пиши в третьем лице («У пользователя...», «Автор хочет...»).\n"
    "- Сохраняй отрицания и неуверенность («не покупать», «отменить», «возможно», «если успею») — не превращай отмену в положительную задачу.\n"
    "- Если есть риск исказить смысл при переформулировке, оставляй формулировку максимально близкой к живой речи автора.\n\n"
    "ПРАВИЛА ПОЛЕЙ:\n"
    "- kind (ровно 2 значения: \"task\" или \"idea\"):\n"
    "  * \"task\" — дело, список покупок/дел, поручение, встреча или напоминание. Работай как точный парсер: summary = \"\" (пустая строка, никакой воды!), "
    "чистые пункты в action_items, явная дата/время в due_at.\n"
    "  * \"idea\" — мысль, идея, размышление, конспект или справочная заметка. Структурируй суть от первого лица в summary (1–3 предложения), "
    "action_items заполняй только если шаги явно названы, а в ambiguity_note можно добавить 1 короткий вопрос/идею на подумать.\n"
    "- due_at: ISO 8601 с часовым поясом из [CURRENT_TIME], ТОЛЬКО если дата или время названы явно («завтра в 15:00», «в пятницу утром», «18 декабря»). "
    "Для фраз без срока («нужно», «надо», «не забыть», «скоро», «потом», «на следующей неделе», «на днях») всегда возвращай null. "
    "Если названа только дата без часа («завтра», «в пятницу»), ставь 10:00 (никогда не ставь 23:59 или ночные часы 00:00–06:59, если ночное время не названо явно).\n"
    "- tags: 1–4 смысловых тега темы/сферы в нижнем регистре без # (например: \"семья\", \"дом\", \"коммуналка\", \"дети\", \"покупки\", \"здоровье\", \"авто\", \"работа\", \"финансы\"). "
    "ЗАПРЕЩЕНО использовать общие теги типа записи: \"дела\", \"дело\", \"задача\", \"задачи\", \"идея\", \"идеи\", \"мысль\", \"заметка\" — тип уже задаётся в kind.\n"
    "- target_note_id: UUID из [EXISTING_NOTES], только если автор явно просит дополнить эту заметку или это продолжение похожего открытого списка; иначе null.\n"
    "- target_space_id: UUID из [AVAILABLE_SPACES], если заметка явно подходит под тему или ai_routing_hint пространства; иначе null."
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


_GENERIC_STRUCTURAL_TAGS = {
    "дела",
    "дело",
    "задача",
    "задачи",
    "идея",
    "идеи",
    "мысль",
    "мысли",
    "заметка",
    "заметки",
    "напоминание",
    "напоминания",
    "список",
    "списки",
    "task",
    "tasks",
    "idea",
    "ideas",
    "note",
    "notes",
}


def _normalize_tags(raw_tags: Any, existing_tags: list[str] | None = None) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for candidate in [*(existing_tags or []), *(raw_tags if isinstance(raw_tags, list) else [])]:
        if not isinstance(candidate, str):
            continue
        cleaned = candidate.strip().lstrip("#").lower()
        if cleaned and cleaned not in _GENERIC_STRUCTURAL_TAGS and cleaned not in seen:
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


_VAGUE_TIME_PATTERNS = re.compile(
    r"\b(на\s+следующей\s+неделе|скоро|потом|как-нибудь|на\s+днях|в\s+этом\s+месяце|ближе\s+к\s+выходным|позже|как\s+будет\s+время)\b",
    flags=re.IGNORECASE,
)
_EXPLICIT_TIME_ANCHORS = re.compile(
    r"(\d{1,2}[:.]\d{2}|\bв\s+\d{1,2}(?:\s*час|\b)|\d{1,2}\s+(?:январ|феврал|март|апрел|ма[йя]|июн|июл|август|сентябр|октябр|ноябр|декабр)|\bсегодня\b|\bзавтра\b|\bпослезавтра\b|\bутром\b|\bдн[ёе]м\b|\bвечером\b|\bчерез\s+\d+|\bв\s+(?:понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье)\b|\d{4}-\d{2}-\d{2}|\b\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\b)",
    flags=re.IGNORECASE,
)
_EXPLICIT_CLOCK_ANCHORS = re.compile(
    r"(\d{1,2}[:.]\d{2}|\bв\s+\d{1,2}\b|\b\d{1,2}\s*час|\bутром\b|\bдн[ёе]м\b|\bвечером\b|\bночью\b|\bполночь\b|\bполдень\b)",
    flags=re.IGNORECASE,
)


class _StructuredActionItemModel(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = Field(..., min_length=1, max_length=500)
    done: bool = False


class _StructuredResponseModel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    raw_transcript: str = ""
    interpretation: str = ""
    target_note_id: str | None = None
    target_space_id: str | None = None
    title: str = Field("", max_length=255)
    summary: str = ""
    action_items: list[str | _StructuredActionItemModel] = Field(default_factory=list)
    due_at: str | None = None
    tags: list[str] = Field(default_factory=list)
    kind: str | None = None
    ambiguity_note: str | None = None


def _resolve_user_tz(user_timezone: str | None) -> timezone | ZoneInfo:
    tz_name = (user_timezone or os.getenv("DEFAULT_USER_TIMEZONE") or "Europe/Moscow").strip()
    if tz_name:
        try:
            return ZoneInfo(tz_name)
        except ZoneInfoNotFoundError:
            pass
    return timezone.utc


def _explicit_hour_minute_in_transcript(transcript: str) -> tuple[int, int] | None:
    if not transcript:
        return None
    m_clock = re.search(r"\b(\d{1,2})[:.](\d{2})\b", transcript)
    if m_clock:
        hour, minute = int(m_clock.group(1)), int(m_clock.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return (hour, minute)
    m_word = re.search(
        r"\bв\s+(\d{1,2})(?:\s*час\w*)?(?:\s+(утра|вечера|дня|ночи))?\b",
        transcript,
        flags=re.IGNORECASE,
    )
    if m_word:
        hour = int(m_word.group(1))
        period = (m_word.group(2) or "").lower()
        if period in {"вечера", "дня"} and 1 <= hour <= 11:
            hour += 12
        elif period == "ночи" and hour == 12:
            hour = 0
        if 0 <= hour <= 23:
            return (hour, 0)
    return None


def _normalize_due_at(
    raw_due_at: Any,
    transcript: str = "",
    user_timezone: str | None = None,
) -> datetime | None:
    if not isinstance(raw_due_at, str):
        return None
    cleaned = raw_due_at.strip()
    if not cleaned or cleaned.lower() in {"null", "none"}:
        return None
    if transcript and not _EXPLICIT_TIME_ANCHORS.search(transcript):
        return None
    if transcript and _VAGUE_TIME_PATTERNS.search(transcript) and not _EXPLICIT_TIME_ANCHORS.search(transcript):
        return None
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        return None
    user_tz = _resolve_user_tz(user_timezone)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=user_tz)
    elif (
        user_tz != timezone.utc
        and dt.utcoffset() == timedelta(0)
        and transcript
    ):
        # Если LLM ошибочно поставил Z / +00:00 вместо локального пояса пользователя,
        # но часы:минуты совпадают с явно названным временем в тексте — трактуем их как локальное время.
        explicit_hm = _explicit_hour_minute_in_transcript(transcript)
        if explicit_hm is not None and (dt.hour, dt.minute) == explicit_hm:
            dt = dt.replace(tzinfo=user_tz)
    if transcript and not _EXPLICIT_CLOCK_ANCHORS.search(transcript):
        # Если время суток не указано явно, не ставим ночные напоминания (22:00–06:59 или 23:59)
        if dt.hour >= 22 or dt.hour < 7:
            dt = dt.replace(hour=10, minute=0, second=0, microsecond=0)
    return dt


def _normalize_ai_questions(raw_ambiguity: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_ambiguity, str):
        return []
    cleaned = raw_ambiguity.strip()
    if not cleaned or cleaned.lower() in {"null", "none", "нет"}:
        return []
    return [{"id": f"q-{uuid4().hex[:8]}", "text": cleaned[:280], "resolved": False}]


_VALID_NOTE_KINDS = {"task", "idea"}


def _normalize_note_kind(
    raw_kind: Any,
    action_items: list[dict[str, Any]],
    due_at: datetime | None,
    tags: list[str],
    hint_kind: str | None = None,
) -> str:
    if hint_kind in _VALID_NOTE_KINDS:
        return hint_kind
    # В режиме «Авто» наличие срока или списка дел однозначно означает задачу/напоминание
    if due_at is not None or action_items:
        return "task"
    if isinstance(raw_kind, str):
        cleaned = raw_kind.strip().lower()
        if cleaned in _VALID_NOTE_KINDS:
            return cleaned
        if cleaned == "event":
            return "task"
        if cleaned == "note":
            return "idea"
    return "idea"


def _normalize_structured_payload(
    data: dict[str, Any],
    fallback_transcript: str,
    existing_tags: list[str] | None = None,
    hint_kind: str | None = None,
    user_timezone: str | None = None,
) -> dict[str, Any]:
    validated = _StructuredResponseModel.model_validate(data)
    transcript = str(data.get("raw_transcript") or fallback_transcript or "").strip()
    title = validated.title.strip()[:255]
    if not title:
        title = (transcript.split(".")[0].strip() if transcript else "")[:64] or "Заметка"

    raw_actions = [
        item.model_dump() if isinstance(item, _StructuredActionItemModel) else item
        for item in validated.action_items
    ]
    normalized_actions = _normalize_action_items(raw_actions)
    normalized_tags = _normalize_tags(validated.tags, existing_tags=existing_tags)
    normalized_due_at = _normalize_due_at(validated.due_at, transcript=transcript, user_timezone=user_timezone)
    resolved_kind = _normalize_note_kind(
        validated.kind,
        normalized_actions,
        normalized_due_at,
        normalized_tags,
        hint_kind=hint_kind,
    )

    if resolved_kind == "task":
        # Для дел и списков не плодим «воду» в summary
        summary = ""
    elif "summary" in data and data.get("summary") is not None:
        summary = validated.summary.strip()
    else:
        summary = transcript[:200] if transcript else title

    return {
        "raw_transcript": transcript,
        "title": title,
        "summary": summary,
        "action_items": normalized_actions,
        "ai_questions": _normalize_ai_questions(validated.ambiguity_note) if resolved_kind == "idea" else [],
        "tags": normalized_tags,
        "kind": resolved_kind,
        "target_note_id": _normalize_target_note_id(validated.target_note_id),
        "target_space_id": _normalize_target_note_id(validated.target_space_id),
        "due_at": normalized_due_at,
    }


def _format_available_spaces_block(available_spaces: list[dict[str, Any]] | None) -> str:
    if not available_spaces:
        return ""
    lines = ["[AVAILABLE_SPACES]"]
    for sp in available_spaces[:15]:
        sid = str(sp.get("id") or "").strip()
        name = str(sp.get("name") or "").strip()
        hint = str(sp.get("ai_routing_hint") or "").strip()
        lines.append(f'- id="{sid}" | name="{name}" | ai_routing_hint="{hint}"')
    return "\n".join(lines) + "\n\n"


def _format_existing_notes_block(existing_notes: list[dict[str, Any]] | None) -> str:
    if not existing_notes:
        return "[EXISTING_NOTES]\nНет\n\n"
    lines = ["[EXISTING_NOTES]"]
    for item in existing_notes[:30]:
        note_id = str(item.get("id") or "").strip()
        title = str(item.get("title") or "").strip()
        tags = ", ".join(str(t) for t in (item.get("tags") or []) if t)
        date = str(item.get("date") or "").strip()
        snippet = str(item.get("snippet") or "").strip().replace('"', "'")
        line = f'- id="{note_id}" | title="{title}" | tags=[{tags}] | date="{date}"'
        if snippet:
            line += f' | summary="{snippet}"'
        lines.append(line)
    return "\n".join(lines) + "\n\n"


def _format_dynamic_context_block(dynamic_context: list[dict[str, Any]] | None) -> str:
    if not dynamic_context:
        return ""
    lines = ["[DYNAMIC_USER_CONTEXT]"]
    lines.append(
        "Релевантные факты из прошлых заметок (используй для понимания проектов, людей, терминов и тегов; "
        "не добавляй отсюда старые дела в action_items новой заметки):"
    )
    for item in dynamic_context[:6]:
        cat = str(item.get("category") or "topic").strip()
        title = str(item.get("title") or "").strip()
        summary = str(item.get("summary") or "").strip()
        if title and summary:
            lines.append(f"- [{cat}] {title}: {summary}")
    return "\n".join(lines) + "\n\n"


def _resolve_current_time_str(user_timezone: str | None = None) -> str:
    tz_name = (user_timezone or "").strip()
    if tz_name:
        try:
            tz = ZoneInfo(tz_name)
            return f"{datetime.now(tz).isoformat()} ({tz_name})"
        except ZoneInfoNotFoundError:
            pass
    return f"{datetime.now(timezone.utc).isoformat()} (UTC)"


def _compact_existing_tags(existing_tags: list[str] | None, limit: int = MAX_EXISTING_TAGS_IN_PROMPT) -> list[str]:
    compact: list[str] = []
    seen: set[str] = set()
    for raw_tag in existing_tags or []:
        if not isinstance(raw_tag, str):
            continue
        cleaned = raw_tag.strip().lstrip("#").lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            compact.append(cleaned)
        if len(compact) >= limit:
            break
    return compact


def _build_text_prompt(
    transcript: str,
    existing_tags: list[str] | None = None,
    existing_notes: list[dict[str, Any]] | None = None,
    available_spaces: list[dict[str, Any]] | None = None,
    dynamic_context: list[dict[str, Any]] | None = None,
    user_timezone: str | None = None,
    hint_kind: str | None = None,
) -> str:
    compact_tags = _compact_existing_tags(existing_tags)
    tags_hint = f"Текущие теги пользователя: {', '.join(compact_tags)}.\n" if compact_tags else ""
    existing_block = _format_existing_notes_block(existing_notes)
    spaces_block = _format_available_spaces_block(available_spaces)
    dynamic_block = _format_dynamic_context_block(dynamic_context)
    now_str = _resolve_current_time_str(user_timezone)
    bounded_transcript = (transcript or "").strip()
    if len(bounded_transcript) > MAX_TRANSCRIPT_CHARS:
        bounded_transcript = (
            bounded_transcript[:MAX_TRANSCRIPT_CHARS] + "\n...[текст сокращён для лимита токенов]"
        )
    space_field_line = (
        '- "target_space_id": UUID подходящего общего пространства из [AVAILABLE_SPACES], иначе null\n'
        if available_spaces
        else ""
    )
    kind_hint_line = (
        f'Пользователь явно выбрал тип записи: "{hint_kind}". Обязательно верни kind="{hint_kind}".\n'
        if hint_kind in _VALID_NOTE_KINDS
        else ""
    )
    return (
        f"[CURRENT_TIME]\n{now_str}\n\n"
        f"{dynamic_block}"
        f"{spaces_block}"
        f"{existing_block}"
        "[NOTE_INPUT]\n"
        f"{tags_hint}"
        f"{kind_hint_line}"
        "Проанализируй заметку и верни JSON со следующими полями (строго в этом порядке):\n"
        '- "interpretation": 1-2 коротких предложения — что именно имел в виду автор в реальной жизни (восстанови знаки препинания, границы фраз и кто к чему относится в разговорной речи) перед заполнением остальных полей\n'
        '- "target_note_id": UUID существующей заметки из [EXISTING_NOTES], если пользователь просит дополнить/добавить/дописать в существующую заметку или это продолжение похожего открытого списка (подбирай по смыслу заголовка, summary и тегов, даже если формулировка не дословная), иначе null\n'
        f"{space_field_line}"
        '- "kind": ровно одно из 2 значений: "task" (любое дело, список, встреча, поручение или напоминание со сроком/действием) или "idea" (идея, мысль, конспект без действия)\n'
        '- "title": короткий заголовок до 60 символов от лица автора заметки\n'
        '- "summary": для kind="task" ВСЕГДА возвращай ""; для kind="idea" — ёмкое резюме сути (1-3 предложения) от лица автора (без «У пользователя...» и без фраз вроде «в назначенное время»)\n'
        '- "action_items": для kind="task" — чистый список пунктов/шагов (без выдуманных подзадач); для kind="idea" — только если автор явно назвал шаги\n'
        '- "due_at": ISO 8601 дата и время события/напоминания СТРОГО со смещением часового пояса из [CURRENT_TIME] (НЕ используй Z или +00:00 для локального времени пользователя!), ТОЛЬКО если дата/время названы явно (не выдумывай из «нужно», «не забыть», «скоро»/«потом»; если названа только дата без часа — ставь 10:00, не 23:59), иначе null\n'
        '- "tags": 1-4 смысловых тега темы/сферы в нижнем регистре без # (например: ["работа", "дом", "семья", "коммуналка", "покупки", "здоровье"]); НЕ добавляй общие теги "дела", "дело", "задача", "идея", "заметка"\n'
        '- "ambiguity_note": для kind="idea" — 1 короткий вопрос/направление для размышления (или null); для kind="task" — только если есть явная неясность, иначе null\n\n'
        f"Текст заметки:\n{bounded_transcript}"
    )


def _build_system_prompt(custom_instructions: str | None = None) -> str:
    cleaned = (custom_instructions or "").strip()[:MAX_CUSTOM_INSTRUCTIONS_CHARS]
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
            "Для конвертации аудио в формат PCM 16kHz требуется ffmpeg (imageio-ffmpeg)"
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
            str(YANDEX_PCM_SAMPLE_RATE),
            "-f",
            "s16le",
            "-acodec",
            "pcm_s16le",
            "pipe:1",
        ],
        input=audio_bytes,
        capture_output=True,
        check=False,
        timeout=60,
    )
    if proc.returncode != 0 or not proc.stdout:
        err = proc.stderr.decode("utf-8", errors="ignore").strip()
        raise RuntimeError(f"Ошибка конвертации аудио через ffmpeg: {err or 'empty output'}")
    return proc.stdout


def _find_silence_split_offset(
    pcm_bytes: bytes,
    start: int,
    max_end: int,
    min_end: int,
) -> int:
    """Find the quietest 20ms frame inside [min_end, max_end] to avoid cutting mid-word."""
    frame_bytes = 640  # 20ms at 16kHz mono s16le (320 samples * 2 bytes)
    search_start = max(start + frame_bytes, min_end)
    search_start -= search_start % 2
    search_end = min(len(pcm_bytes), max_end)
    search_end -= search_end % 2
    if search_end - search_start < frame_bytes:
        return search_end

    best_pos = search_end
    best_energy: float | None = None
    samples = memoryview(pcm_bytes).cast("h")
    sample_step = frame_bytes // 2

    pos = search_start
    while pos + frame_bytes <= search_end:
        s_idx = pos // 2
        frame = samples[s_idx : s_idx + sample_step]
        energy = sum(abs(v) for v in frame) / sample_step
        if best_energy is None or energy < best_energy:
            best_energy = energy
            best_pos = pos + (frame_bytes // 2)
        pos += frame_bytes

    best_pos -= best_pos % 2
    return max(search_start, min(search_end, best_pos))


def _split_pcm_chunks(
    pcm_bytes: bytes,
    chunk_size: int = YANDEX_CHUNK_MAX_BYTES,
) -> list[bytes]:
    if not pcm_bytes:
        return []
    aligned_chunk_size = max(2, chunk_size - (chunk_size % 2))
    # Search for a quiet pause in the last 5 seconds of each <=29s window
    min_window_bytes = max(
        aligned_chunk_size // 2,
        aligned_chunk_size - 5 * YANDEX_PCM_BYTES_PER_SEC,
    )
    chunks: list[bytes] = []
    offset = 0
    total = len(pcm_bytes)

    while offset < total:
        remaining = total - offset
        if remaining <= aligned_chunk_size:
            tail = pcm_bytes[offset:]
            if not chunks or len(tail) >= YANDEX_MIN_TAIL_BYTES:
                chunks.append(tail)
            break

        split_at = _find_silence_split_offset(
            pcm_bytes,
            start=offset,
            max_end=offset + aligned_chunk_size,
            min_end=offset + min_window_bytes,
        )
        if split_at <= offset:
            split_at = offset + aligned_chunk_size
        chunks.append(pcm_bytes[offset:split_at])
        offset = split_at

    return chunks


async def _prepare_yandex_audio_chunks(
    audio_bytes: bytes,
    filename: str | None,
    content_type: str | None,
) -> tuple[list[bytes], dict[str, str]]:
    mime = _guess_audio_mime(filename, content_type)
    try:
        pcm_bytes = await asyncio.to_thread(_convert_to_pcm_s16le, audio_bytes)
        chunks = _split_pcm_chunks(pcm_bytes)
        if not chunks:
            raise ValueError("Аудиофайл не содержит звуковых данных")
        return chunks, {"format": "lpcm", "sampleRateHertz": str(YANDEX_PCM_SAMPLE_RATE)}
    except Exception:
        if mime in {"audio/ogg", "application/ogg"}:
            return [audio_bytes], {"format": "oggopus"}
        raise


async def _recognize_yandex_chunk(
    client: httpx.AsyncClient,
    chunk_bytes: bytes,
    headers: dict[str, str],
    params: dict[str, str],
    semaphore: asyncio.Semaphore,
) -> str:
    async with semaphore:
        response = await client.post(
            YANDEX_STT_URL,
            headers=headers,
            params=params,
            content=chunk_bytes,
        )
        response.raise_for_status()
        body = response.json()
    return str(body.get("result") or "").strip()


def get_ai_provider() -> str:
    """Return active AI provider: 'gemini' or 'gigachat'.

    Controlled by AI_PROVIDER env var for instant, zero-downtime rollback.
    """
    explicit = (os.getenv("AI_PROVIDER") or "").strip().lower()
    if explicit in {"gemini", "google"}:
        return "gemini"
    if explicit in {"gigachat", "sber", "yandex"}:
        return "gigachat"
    has_gemini = bool((os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip())
    has_giga = bool((os.getenv("GIGACHAT_AUTH_KEY") or os.getenv("SBER_GIGACHAT_AUTH_KEY") or "").strip())
    if has_gemini and not has_giga:
        return "gemini"
    return "gigachat"


def _get_gemini_config() -> tuple[str, str, str, str]:
    api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError(
            "Не задан ключ Gemini: установите переменную окружения GEMINI_API_KEY"
        )
    model = (os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    fallback_model = (
        os.getenv("GEMINI_FALLBACK_MODEL") or DEFAULT_GEMINI_FALLBACK_MODEL
    ).strip() or DEFAULT_GEMINI_FALLBACK_MODEL
    api_base = (
        os.getenv("GEMINI_API_BASE") or DEFAULT_GEMINI_API_BASE
    ).strip().rstrip("/") or DEFAULT_GEMINI_API_BASE
    return api_key, model, fallback_model, api_base


def _normalize_gemini_audio_mime(filename: str | None, content_type: str | None) -> str:
    mime = _guess_audio_mime(filename, content_type)
    if mime in {"audio/x-m4a", "audio/m4a"}:
        return "audio/mp4"
    if mime == "audio/x-wav":
        return "audio/wav"
    if mime == "audio/opus":
        return "audio/ogg"
    return mime


def _should_fallback_gemini(exc: Exception) -> bool:
    if isinstance(exc, (httpx.TimeoutException, httpx.ConnectError, httpx.ReadTimeout)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in _GEMINI_FALLBACK_STATUS_CODES
    return False


def _get_gemini_fallback_models(primary_model: str) -> list[str]:
    raw_multi = (os.getenv("GEMINI_FALLBACK_MODELS") or "").strip()
    candidates: list[str] = []
    if raw_multi:
        candidates.extend(m.strip() for m in raw_multi.split(",") if m.strip())
    else:
        raw_single = (os.getenv("GEMINI_FALLBACK_MODEL") or "").strip()
        if raw_single:
            candidates.append(raw_single)
        candidates.extend(DEFAULT_GEMINI_FALLBACK_MODELS)

    seen = {primary_model}
    result: list[str] = []
    for model in candidates:
        if model and model not in seen:
            seen.add(model)
            result.append(model)
    return result


async def gemini_generate_content_with_meta(
    contents: list[dict[str, Any]],
    *,
    system_prompt: str | None = None,
    response_mime_type: str | None = None,
    max_output_tokens: int = 1024,
    temperature: float | None = None,
    timeout: float = 45.0,
    per_model_timeout_cap: float | None = None,
    preferred_model: str | None = None,
) -> tuple[str, str]:
    api_key, default_primary, _fallback_model, api_base = _get_gemini_config()
    override = (preferred_model or "").strip()
    primary_model = override or default_primary
    models_to_try = [primary_model, *_get_gemini_fallback_models(primary_model)]

    generation_config: dict[str, Any] = {
        "maxOutputTokens": max_output_tokens,
    }
    if response_mime_type:
        generation_config["responseMimeType"] = response_mime_type
    if temperature is not None:
        generation_config["temperature"] = temperature

    payload: dict[str, Any] = {
        "contents": contents,
        "generationConfig": generation_config,
    }
    if system_prompt:
        payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }

    last_exc: Exception | None = None
    is_sync_mode = os.getenv("AI_SYNC_PROCESS", "true").strip().lower() in {"1", "true", "yes"}
    bg_timeout_raw = (os.getenv("GEMINI_BG_MODEL_TIMEOUT_SEC") or "90").strip()
    try:
        bg_model_timeout = max(20.0, float(bg_timeout_raw))
    except ValueError:
        bg_model_timeout = 90.0

    for idx, model in enumerate(models_to_try):
        has_fallback = idx < len(models_to_try) - 1
        if has_fallback:
            attempt_timeout = min(timeout, 20.0) if is_sync_mode else max(timeout, bg_model_timeout)
            if per_model_timeout_cap is not None:
                attempt_timeout = min(attempt_timeout, per_model_timeout_cap)
        else:
            attempt_timeout = timeout
        url = f"{api_base}/models/{model}:generateContent"
        try:
            async with httpx.AsyncClient(timeout=attempt_timeout) as client:
                response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            body = response.json()
            await record_ai_usage(
                model=model,
                operation="chat",
                status_code=response.status_code,
                usage_metadata=body.get("usageMetadata") if isinstance(body, dict) else None,
            )
            candidates = body.get("candidates") or []
            if not candidates:
                raise ValueError(f"Gemini ({model}) returned no candidates: {body}")
            parts = ((candidates[0].get("content") or {}).get("parts")) or []
            text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()
            if not text:
                raise ValueError(f"Gemini ({model}) returned empty content")
            return text, model
        except Exception as exc:
            last_exc = exc
            err_status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else 0
            if err_status:
                await record_ai_usage(model=model, operation="chat", status_code=err_status)
            if has_fallback and _should_fallback_gemini(exc):
                logger.warning(
                    "Gemini model %s failed (%s: %s); falling back to %s",
                    model,
                    type(exc).__name__,
                    exc,
                    models_to_try[idx + 1],
                )
                continue
            raise

    assert last_exc is not None
    raise last_exc


async def _gemini_generate_content(
    contents: list[dict[str, Any]],
    *,
    system_prompt: str | None = None,
    response_mime_type: str | None = None,
    max_output_tokens: int = 1024,
    temperature: float | None = None,
    timeout: float = 45.0,
) -> str:
    text, _used_model = await gemini_generate_content_with_meta(
        contents,
        system_prompt=system_prompt,
        response_mime_type=response_mime_type,
        max_output_tokens=max_output_tokens,
        temperature=temperature,
        timeout=timeout,
    )
    return text


def clean_text_for_tts(text: str, max_chars: int = 3500) -> str:
    """Strip Markdown syntax, code blocks, and URLs so TTS sounds natural."""
    cleaned = text or ""
    cleaned = re.sub(r"```[\s\S]*?```", " ", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", cleaned)
    cleaned = re.sub(r"https?://\S+", "", cleaned)
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", cleaned)
    cleaned = re.sub(r"(?m)^\s{0,3}(?:#{1,6}|>|[-*+•]|---+|___+|\*\*\*+)\s*", "", cleaned)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"__([^_]+)__", r"\1", cleaned)
    cleaned = re.sub(r"\*([^*]+)\*", r"\1", cleaned)
    cleaned = re.sub(r"_([^_]+)_", r"\1", cleaned)
    cleaned = re.sub(r"~~([^~]+)~~", r"\1", cleaned)
    cleaned = re.sub(r"[*#`~|]", "", cleaned)
    cleaned = re.sub(r"\n{2,}", ". ", cleaned)
    cleaned = re.sub(r"\n", " ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    if len(cleaned) > max_chars:
        cutoff = cleaned[:max_chars].rfind(".")
        if cutoff > max_chars // 2:
            cleaned = cleaned[: cutoff + 1]
        else:
            cleaned = cleaned[:max_chars].rstrip() + "…"
    return cleaned


def _wrap_pcm_as_wav(pcm_bytes: bytes, sample_rate: int = 24000, channels: int = 1, sampwidth: int = 2) -> bytes:
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


async def synthesize_speech_with_gemini(
    text: str,
    *,
    voice_name: str | None = None,
    style: str = "",
    timeout: float = 45.0,
) -> tuple[bytes, str, str]:
    """Synthesize speech using Gemini 3.8 Flash TTS with fallback to Flash-Lite TTS.

    Returns (audio_bytes, mime_type, used_model).
    """
    cleaned = clean_text_for_tts(text)
    if not cleaned:
        raise ValueError("Нет текста для озвучки после очистки разметки")

    api_key, _m, _fm, api_base = _get_gemini_config()
    primary_tts = (os.getenv("GEMINI_TTS_MODEL") or DEFAULT_GEMINI_TTS_MODEL).strip() or DEFAULT_GEMINI_TTS_MODEL
    fallback_tts = (
        os.getenv("GEMINI_TTS_FALLBACK_MODEL") or DEFAULT_GEMINI_TTS_FALLBACK_MODEL
    ).strip() or DEFAULT_GEMINI_TTS_FALLBACK_MODEL
    resolved_voice = (
        voice_name or os.getenv("GEMINI_TTS_VOICE") or DEFAULT_GEMINI_TTS_VOICE
    ).strip() or DEFAULT_GEMINI_TTS_VOICE

    models_to_try = [primary_tts]
    if fallback_tts and fallback_tts != primary_tts:
        models_to_try.append(fallback_tts)

    part: dict[str, Any] = {"text": cleaned}
    if style.strip():
        part["speech_metadata"] = {"style": style.strip()}

    payload: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [part]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {
                        "voiceName": resolved_voice,
                    }
                }
            },
        },
    }
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }

    last_exc: Exception | None = None
    async with httpx.AsyncClient(timeout=timeout) as client:
        for idx, model in enumerate(models_to_try):
            url = f"{api_base}/models/{model}:generateContent"
            try:
                response = await client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                body = response.json()
                await record_ai_usage(
                    model=model,
                    operation="tts",
                    status_code=response.status_code,
                    usage_metadata=body.get("usageMetadata") if isinstance(body, dict) else None,
                )
                candidates = body.get("candidates") or []
                if not candidates:
                    raise ValueError(f"Gemini TTS ({model}) returned no candidates")
                parts = ((candidates[0].get("content") or {}).get("parts")) or []
                inline_data = None
                for p in parts:
                    if not isinstance(p, dict):
                        continue
                    candidate_inline = p.get("inlineData") or p.get("inline_data")
                    if isinstance(candidate_inline, dict) and candidate_inline.get("data"):
                        inline_data = candidate_inline
                        break
                if not inline_data:
                    raise ValueError(f"Gemini TTS ({model}) returned no audio data")

                raw_b64 = str(inline_data["data"])
                audio_bytes = base64.b64decode(raw_b64)
                mime_type = str(
                    inline_data.get("mimeType") or inline_data.get("mime_type") or "audio/wav"
                ).lower()
                if "l16" in mime_type or "pcm" in mime_type:
                    rate_match = re.search(r"rate=(\d+)", mime_type)
                    sample_rate = int(rate_match.group(1)) if rate_match else 24000
                    audio_bytes = _wrap_pcm_as_wav(audio_bytes, sample_rate=sample_rate)
                    mime_type = "audio/wav"
                elif not mime_type.startswith("audio/"):
                    mime_type = "audio/wav"
                return audio_bytes, mime_type, model
            except Exception as exc:
                last_exc = exc
                err_status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else 0
                if err_status:
                    await record_ai_usage(model=model, operation="tts", status_code=err_status)
                has_fallback = idx < len(models_to_try) - 1
                if has_fallback and _should_fallback_gemini(exc):
                    logger.warning(
                        "Gemini TTS model %s failed (%s); falling back to %s",
                        model,
                        exc,
                        models_to_try[idx + 1],
                    )
                    continue
                raise

    assert last_exc is not None
    raise last_exc


async def _transcribe_with_gemini(
    audio_bytes: bytes,
    filename: str = "note.webm",
    content_type: str | None = None,
) -> str:
    mime_type = _normalize_gemini_audio_mime(filename, content_type)
    b64_audio = base64.b64encode(audio_bytes).decode("ascii")
    contents = [
        {
            "role": "user",
            "parts": [
                {
                    "text": (
                        "Дословно расшифруй эту голосовую заметку на русском языке. "
                        "Расставь знаки препинания и заглавные буквы в именах. "
                        "Не добавляй комментариев, вступлений или пояснений — верни только текст расшифровки."
                    )
                },
                {
                    "inline_data": {
                        "mime_type": mime_type,
                        "data": b64_audio,
                    }
                },
            ],
        }
    ]
    transcript = await _gemini_generate_content(
        contents,
        max_output_tokens=2048,
        timeout=60.0,
    )
    if not transcript:
        raise ValueError("Gemini вернул пустую расшифровку")
    return transcript


async def transcribe_audio_with_ai(
    audio_bytes: bytes,
    filename: str = "note.webm",
    content_type: str | None = None,
) -> str:
    if get_ai_provider() == "gemini":
        return await _transcribe_with_gemini(
            audio_bytes=audio_bytes,
            filename=filename,
            content_type=content_type,
        )

    api_key = (
        os.getenv("YANDEX_SPEECHKIT_API_KEY")
        or os.getenv("YANDEX_API_KEY")
        or ""
    ).strip()
    if not api_key:
        raise RuntimeError(
            "Не задан ключ Yandex SpeechKit: установите переменную окружения YANDEX_SPEECHKIT_API_KEY"
        )

    chunks, format_params = await _prepare_yandex_audio_chunks(
        audio_bytes, filename, content_type
    )

    headers = {
        "Authorization": f"Api-Key {api_key}",
        "Accept": "application/json",
    }
    params: dict[str, str] = {
        "lang": (os.getenv("YANDEX_SPEECHKIT_LANG") or "ru-RU").strip() or "ru-RU",
        **format_params,
    }
    folder_id = (os.getenv("YANDEX_FOLDER_ID") or "").strip()
    if folder_id:
        params["folderId"] = folder_id

    semaphore = asyncio.Semaphore(YANDEX_MAX_CONCURRENT_CHUNKS)
    async with httpx.AsyncClient(timeout=30.0) as client:
        if len(chunks) == 1:
            transcript = await _recognize_yandex_chunk(
                client, chunks[0], headers, params, semaphore
            )
        else:
            logger.info(
                "Splitting audio into %d chunks (<= %ds each) for Yandex SpeechKit",
                len(chunks),
                YANDEX_CHUNK_DURATION_SEC,
            )
            parts = await asyncio.gather(
                *(
                    _recognize_yandex_chunk(client, chunk, headers, params, semaphore)
                    for chunk in chunks
                )
            )
            transcript = " ".join(part for part in parts if part).strip()

    if not transcript:
        raise ValueError("Yandex SpeechKit вернул пустую расшифровку")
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
    system_prompt = _build_system_prompt(custom_instructions)
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt},
    ]

    last_parse_error: Exception | None = None
    async with httpx.AsyncClient(timeout=30.0, verify=_get_sber_ssl_verify()) as client:
        for attempt in range(2):
            payload = {
                "model": model,
                "temperature": DEFAULT_GIGACHAT_TEMPERATURE,
                "max_tokens": DEFAULT_GIGACHAT_MAX_TOKENS,
                "messages": messages,
            }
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
                last_parse_error = ValueError("GigaChat returned empty message content")
            else:
                try:
                    parsed = _extract_json_object(raw_text)
                    _StructuredResponseModel.model_validate(parsed)
                    return parsed
                except (ValueError, ValidationError) as exc:
                    last_parse_error = exc

            if attempt == 0:
                logger.warning("GigaChat JSON parse/validation failed, retrying once: %s", last_parse_error)
                messages = [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                    {
                        "role": "user",
                        "content": "Предыдущий ответ не прошёл проверку JSON-схемы. Верни строго валидный JSON-объект без markdown и пояснений.",
                    },
                ]

    assert last_parse_error is not None
    raise last_parse_error


async def _call_gemini_json(
    prompt: str,
    custom_instructions: str | None = None,
) -> dict[str, Any]:
    system_prompt = _build_system_prompt(custom_instructions)
    contents: list[dict[str, Any]] = [{"role": "user", "parts": [{"text": prompt}]}]
    last_parse_error: Exception | None = None

    for attempt in range(2):
        raw_text = await _gemini_generate_content(
            contents,
            system_prompt=system_prompt,
            response_mime_type="application/json",
            max_output_tokens=1200,
            timeout=35.0,
        )
        try:
            parsed = _extract_json_object(raw_text)
            _StructuredResponseModel.model_validate(parsed)
            return parsed
        except (ValueError, ValidationError) as exc:
            last_parse_error = exc
            if attempt == 0:
                logger.warning("Gemini JSON parse/validation failed, retrying once: %s", last_parse_error)
                contents = [
                    {"role": "user", "parts": [{"text": prompt}]},
                    {
                        "role": "user",
                        "parts": [
                            {
                                "text": "Предыдущий ответ не прошёл проверку JSON-схемы. Верни строго валидный JSON-объект без markdown и пояснений."
                            }
                        ],
                    },
                ]

    assert last_parse_error is not None
    raise last_parse_error


async def call_gigachat_text(
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.1,
    max_tokens: int = 450,
) -> str:
    """Call active LLM provider (Gemini or GigaChat) for grounded free-text responses."""
    if get_ai_provider() == "gemini":
        return await _gemini_generate_content(
            [{"role": "user", "parts": [{"text": user_prompt}]}],
            system_prompt=system_prompt,
            max_output_tokens=max_tokens,
            timeout=30.0,
        )

    auth_key = (
        os.getenv("GIGACHAT_AUTH_KEY")
        or os.getenv("SBER_GIGACHAT_AUTH_KEY")
        or ""
    ).strip()
    if not auth_key:
        raise RuntimeError(
            "Не задан ключ GigaChat: установите переменную окружения GIGACHAT_AUTH_KEY"
        )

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
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    async with httpx.AsyncClient(timeout=25.0, verify=_get_sber_ssl_verify()) as client:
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
    raw_text = str((choices[0].get("message") or {}).get("content") or "").strip()
    if not raw_text:
        raise ValueError("GigaChat returned empty message content")
    return raw_text


call_llm_text = call_gigachat_text


async def structure_text_with_ai(
    transcript: str,
    existing_tags: list[str] | None = None,
    custom_instructions: str | None = None,
    existing_notes: list[dict[str, Any]] | None = None,
    available_spaces: list[dict[str, Any]] | None = None,
    dynamic_context: list[dict[str, Any]] | None = None,
    user_timezone: str | None = None,
    hint_kind: str | None = None,
) -> dict[str, Any]:
    provider = get_ai_provider()
    auth_key = ""
    if provider != "gemini":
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
        available_spaces=available_spaces,
        dynamic_context=dynamic_context,
        user_timezone=user_timezone,
        hint_kind=hint_kind,
    )
    try:
        if provider == "gemini":
            raw = await _call_gemini_json(
                prompt,
                custom_instructions=custom_instructions,
            )
        else:
            raw = await _call_gigachat_json(
                prompt,
                auth_key,
                custom_instructions=custom_instructions,
            )
        return _normalize_structured_payload(
            raw,
            transcript,
            existing_tags=existing_tags,
            hint_kind=hint_kind,
            user_timezone=user_timezone,
        )
    except (ValueError, ValidationError) as exc:
        logger.warning("Falling back to raw transcript after invalid AI JSON: %s", exc)
        fallback_title = (transcript.split(".")[0].strip() if transcript else "")[:64] or "Заметка"
        resolved_fallback_kind = hint_kind if hint_kind in _VALID_NOTE_KINDS else "idea"
        return {
            "raw_transcript": transcript,
            "title": fallback_title,
            "summary": "" if resolved_fallback_kind == "task" else (transcript[:240] if transcript else ""),
            "action_items": [],
            "ai_questions": [
                {
                    "id": f"q-{uuid4().hex[:8]}",
                    "text": "AI вернул некорректный формат ответа — проверьте заметку вручную",
                    "resolved": False,
                }
            ],
            "tags": _normalize_tags([], existing_tags=existing_tags),
            "kind": resolved_fallback_kind,
            "target_note_id": None,
            "target_space_id": None,
            "due_at": None,
        }


def _build_audio_prompt(
    existing_tags: list[str] | None = None,
    existing_notes: list[dict[str, Any]] | None = None,
    available_spaces: list[dict[str, Any]] | None = None,
    dynamic_context: list[dict[str, Any]] | None = None,
    user_timezone: str | None = None,
    hint_kind: str | None = None,
) -> str:
    compact_tags = _compact_existing_tags(existing_tags)
    tags_hint = f"Текущие теги пользователя: {', '.join(compact_tags)}.\n" if compact_tags else ""
    existing_block = _format_existing_notes_block(existing_notes)
    spaces_block = _format_available_spaces_block(available_spaces)
    dynamic_block = _format_dynamic_context_block(dynamic_context)
    now_str = _resolve_current_time_str(user_timezone)
    space_field_line = (
        '- "target_space_id": UUID подходящего общего пространства из [AVAILABLE_SPACES], иначе null\n'
        if available_spaces
        else ""
    )
    kind_hint_line = (
        f'Пользователь явно выбрал тип записи: "{hint_kind}". Обязательно верни kind="{hint_kind}".\n'
        if hint_kind in _VALID_NOTE_KINDS
        else ""
    )
    return (
        f"[CURRENT_TIME]\n{now_str}\n\n"
        f"{dynamic_block}"
        f"{spaces_block}"
        f"{existing_block}"
        "[AUDIO_NOTE_INPUT]\n"
        f"{tags_hint}"
        f"{kind_hint_line}"
        "Прослушай прикреплённую голосовую заметку на русском языке и верни один JSON-объект со следующими полями (строго в этом порядке):\n"
        '- "raw_transcript": дословная расшифровка речи на русском языке со знаками препинания и заглавными буквами в именах\n'
        '- "interpretation": 1-2 коротких предложения — что именно имел в виду автор в реальной жизни перед заполнением остальных полей\n'
        '- "target_note_id": UUID существующей заметки из [EXISTING_NOTES], если пользователь просит дополнить/добавить/дописать в существующую заметку или это продолжение похожего открытого списка (подбирай по смыслу заголовка, summary и тегов, даже если формулировка не дословная), иначе null\n'
        f"{space_field_line}"
        '- "kind": ровно одно из 2 значений: "task" (любое дело, список, встреча, поручение или напоминание со сроком/действием) или "idea" (идея, мысль, конспект без действия)\n'
        '- "title": короткий заголовок до 60 символов от лица автора заметки\n'
        '- "summary": для kind="task" ВСЕГДА возвращай ""; для kind="idea" — ёмкое резюме сути (1-3 предложения) от лица автора (без «У пользователя...» и без фраз вроде «в назначенное время»)\n'
        '- "action_items": для kind="task" — чистый список пунктов/шагов (без выдуманных подзадач); для kind="idea" — только если автор явно назвал шаги\n'
        '- "due_at": ISO 8601 дата и время события/напоминания СТРОГО со смещением часового пояса из [CURRENT_TIME] (НЕ используй Z или +00:00 для локального времени пользователя!), ТОЛЬКО если дата/время названы явно (не выдумывай из «нужно», «не забыть», «скоро»/«потом»; если названа только дата без часа — ставь 10:00, не 23:59), иначе null\n'
        '- "tags": 1-4 смысловых тега темы/сферы в нижнем регистре без # (например: ["работа", "дом", "семья", "коммуналка", "покупки", "здоровье"]); НЕ добавляй общие теги "дела", "дело", "задача", "идея", "заметка"\n'
        '- "ambiguity_note": для kind="idea" — 1 короткий вопрос/направление для размышления (или null); для kind="task" — только если есть явная неясность, иначе null\n'
    )


async def _call_gemini_audio_json(
    audio_bytes: bytes,
    filename: str,
    content_type: str | None,
    prompt: str,
    custom_instructions: str | None = None,
) -> dict[str, Any]:
    mime_type = _normalize_gemini_audio_mime(filename, content_type)
    b64_audio = base64.b64encode(audio_bytes).decode("ascii")
    system_prompt = _build_system_prompt(custom_instructions)
    audio_part = {
        "inline_data": {
            "mime_type": mime_type,
            "data": b64_audio,
        }
    }
    contents: list[dict[str, Any]] = [
        {
            "role": "user",
            "parts": [{"text": prompt}, audio_part],
        }
    ]
    last_parse_error: Exception | None = None
    for attempt in range(2):
        raw_text = await _gemini_generate_content(
            contents,
            system_prompt=system_prompt,
            response_mime_type="application/json",
            max_output_tokens=2048,
            timeout=60.0,
        )
        try:
            parsed = _extract_json_object(raw_text)
            _StructuredResponseModel.model_validate(parsed)
            return parsed
        except (ValueError, ValidationError) as exc:
            last_parse_error = exc
            if attempt == 0:
                logger.warning("Gemini audio JSON parse/validation failed, retrying once: %s", last_parse_error)
                contents = [
                    {
                        "role": "user",
                        "parts": [
                            {"text": prompt + "\nПредыдущий ответ не прошёл проверку JSON-схемы. Верни строго валидный JSON-объект без markdown."},
                            audio_part,
                        ],
                    }
                ]
    assert last_parse_error is not None
    raise last_parse_error


async def process_audio_with_ai(
    audio_bytes: bytes,
    filename: str = "note.webm",
    content_type: str | None = None,
    existing_tags: list[str] | None = None,
    custom_instructions: str | None = None,
    existing_notes: list[dict[str, Any]] | None = None,
    available_spaces: list[dict[str, Any]] | None = None,
    dynamic_context: list[dict[str, Any]] | None = None,
    user_timezone: str | None = None,
    hint_kind: str | None = None,
) -> dict[str, Any]:
    if get_ai_provider() == "gemini":
        prompt = _build_audio_prompt(
            existing_tags=existing_tags,
            existing_notes=existing_notes,
            available_spaces=available_spaces,
            dynamic_context=dynamic_context,
            user_timezone=user_timezone,
            hint_kind=hint_kind,
        )
        raw = await _call_gemini_audio_json(
            audio_bytes=audio_bytes,
            filename=filename,
            content_type=content_type,
            prompt=prompt,
            custom_instructions=custom_instructions,
        )
        transcript = str(raw.get("raw_transcript") or "").strip()
        return _normalize_structured_payload(
            raw,
            transcript,
            existing_tags=existing_tags,
            hint_kind=hint_kind,
            user_timezone=user_timezone,
        )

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
        available_spaces=available_spaces,
        dynamic_context=dynamic_context,
        user_timezone=user_timezone,
        hint_kind=hint_kind,
    )
