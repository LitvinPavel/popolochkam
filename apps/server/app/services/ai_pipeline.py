"""AI pipeline for PoPoLochkam: Yandex SpeechKit (STT) + Sber GigaChat-3-Ultra (LLM)."""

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
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger(__name__)

SBER_OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
YANDEX_STT_URL = "https://stt.api.cloud.yandex.net/speech/v1/stt:recognize"
GIGACHAT_CHAT_URL = "https://api.giga.chat/v1/chat/completions"

DEFAULT_GIGACHAT_MODEL = "GigaChat-3-Ultra"
DEFAULT_GIGACHAT_SCOPE = "GIGACHAT_API_PERS"
DEFAULT_GIGACHAT_TEMPERATURE = 0.05
DEFAULT_GIGACHAT_MAX_TOKENS = 700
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
    "Ты — ассистент приложения «По полочкам», который превращает голосовые и текстовые заметки "
    "в структурированные карточки Second Brain на русском языке.\n"
    "Отвечай строго валидным JSON без markdown-обёрток.\n"
    "СТРОГИЕ ПРАВИЛА ТОЧНОСТИ (АНТИ-ГАЛЛЮЦИНАЦИИ):\n"
    "- Опирайся ТОЛЬКО на факты, имена, даты и действия, которые явно присутствуют в тексте заметки.\n"
    "- КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО додумывать, дописывать или выдумывать дополнительные задачи, детали, имена или сроки, которых автор не озвучивал.\n"
    "- Блок [USER_PROFILE_INSTRUCTIONS] используй ТОЛЬКО для понимания терминов, сокращений и выбора тегов; НИКОГДА не копируй примеры или задачи из профиля в результат.\n"
    "- В массив action_items добавляй только те конкретные действия/поручения, которые прямо сформулированы в тексте заметки (иначе возвращай []).\n"
    "Правила для title и summary:\n"
    "- Пиши от первого лица (от лица автора заметки) или в лаконичной форме собственных мыслей/задач автора.\n"
    "- ЗАПРЕЩЕНО писать от третьего лица («У пользователя...», «Пользователь хочет...», «Автор отмечает...»).\n"
    "- Сохраняй живой смысл и намерение автора, делая формулировки точными и без искажений.\n"
    "- Если исходный текст короткий (меньше ~20 слов) или представляет собой только список задач/напоминание без дополнительного контекста, НЕ пиши «воду» и не пересказывай заголовок другими словами — верни summary: \"\".\n"
    "Правила разбора разговорной речи и русской грамматики (КРИТИЧНО):\n"
    "- Текст часто поступает из распознавания речи (STT) — без знаков препинания, с маленькой буквы и с разговорным порядком слов, когда определение или уточнение стоит в конце фразы.\n"
    "- Всегда восстанавливай связи между словами по морфологическому согласованию (роду, числу и падежу), а не по простому соседству слов.\n"
    "- НИКОГДА не меняй притяжательное прилагательное (катин, сашин, мамин, папин) на существительное в родительном падеже (Кати, Саши, мамы), если оно стоит после другого существительного и меняет смысл.\n"
    "- Восстанавливай заглавные буквы в именах собственных (Катин, Сашин, Москва и т.п.).\n"
    "- Если есть риск исказить смысл при перестановке слов, оставляй формулировку максимально близкой к исходнику.\n"
    "Примеры правильного разбора разговорного порядка слов:\n"
    "- «Нужно забрать комбинезон из ремонта катин» -> слово «катин» (муж. р., ед. ч., вин. п.) относится к «комбинезон», а не к «из ремонта». Верно: title=\"Забрать Катин комбинезон из ремонта\", action_items=[\"Забрать Катин комбинезон из ремонта\"]. Неверно: «Забрать комбинезон из ремонта Кати».\n"
    "- «купить корм в зоомагазине для кота сухой» -> «сухой» относится к «корм». Верно: title=\"Купить сухой корм для кота\", action_items=[\"Купить сухой корм для кота в зоомагазине\"].\n"
    "Правила для поля due_at:\n"
    "- Если в заметке явно упоминается дата или время для встречи, события или напоминания "
    "(например: «завтра в 15:00», «в пятницу утром», «25 декабря в 10:30»), верни ISO 8601 timestamp "
    "с часовым поясом (ориентируйся на [CURRENT_TIME]). Иначе верни null.\n"
    "- КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО придумывать due_at из расплывчатых фраз («на следующей неделе», «скоро», «потом», «как-нибудь», «на днях», «в этом месяце», «ближе к выходным», «позже») — для них всегда возвращай due_at: null.\n"
    "Правила сохранения отрицаний и модальности:\n"
    "- Сохраняй отрицания и неуверенность («не покупать», «не надо», «отменить», «возможно», «если успею», «под вопросом») в summary и action_items.\n"
    "- Никогда не превращай отменённое или отрицаемое действие в обычную положительную задачу.\n"
    "Правила для поля ambiguity_note:\n"
    "- Если в заметке есть неясность, противоречие, неполные данные или неуверенный срок/поручение, которые стоит перепроверить автору, верни короткий уточняющий вопрос на русском языке в ambiguity_note. Иначе верни null.\n"
    "Правила для поля target_note_id:\n"
    "- Если в блоке [EXISTING_NOTES] есть заметка и пользователь ЯВНО просит дополнить/дописать именно её "
    "(например: «Добавь в заметку про...», «Допиши к списку покупок...»), верни её UUID в target_note_id.\n"
    "- Во всех остальных случаях или при малейшем сомнении возвращай target_note_id: null.\n"
    "Правила для поля target_space_id:\n"
    "- Если в блоке [AVAILABLE_SPACES] есть общие пространства с подходящей темой или подсказкой ai_routing_hint, "
    "и заметка явно относится к одному из них, верни его UUID в target_space_id. Иначе верни target_space_id: null.\n"
    "Правила для поля kind (ровно 2 базовые сущности: \"task\" или \"idea\"):\n"
    "- \"task\" — Дело, список (покупки, чек-лист уборки), поручение, встреча или напоминание с датой/временем.\n"
    "- \"idea\" — Идея, мысль, размышление, гипотеза, конспект или справочная заметка.\n"
    "- Если kind = \"task\": работай строго как парсер без фантазии! Возвращай summary: \"\" (пустую строку, без воды и пересказа заголовка), "
    "разбивай пункты в чистый action_items, извлекай due_at при явной дате/времени и проверяй [EXISTING_NOTES] на похожий открытый список для target_note_id.\n"
    "- Если kind = \"idea\": грамотно структурируй мысль от первого лица в summary, не выдумывай лишних action_items (если их не было), "
    "и при необходимости добавь в ambiguity_note 1 короткую идею/вопрос для размышления."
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


_VAGUE_TIME_PATTERNS = re.compile(
    r"\b(на\s+следующей\s+неделе|скоро|потом|как-нибудь|на\s+днях|в\s+этом\s+месяце|ближе\s+к\s+выходным|позже|как\s+будет\s+время)\b",
    flags=re.IGNORECASE,
)
_EXPLICIT_TIME_ANCHORS = re.compile(
    r"(\d{1,2}[:.]\d{2}|\d{1,2}\s+(?:январ|феврал|март|апрел|ма[йя]|июн|июл|август|сентябр|октябр|ноябр|декабр)|\bсегодня\b|\bзавтра\b|\bпослезавтра\b|\bв\s+(?:понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье)\b|\d{4}-\d{2}-\d{2})",
    flags=re.IGNORECASE,
)


class _StructuredActionItemModel(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = Field(..., min_length=1, max_length=500)
    done: bool = False


class _StructuredResponseModel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    target_note_id: str | None = None
    target_space_id: str | None = None
    title: str = Field("", max_length=255)
    summary: str = ""
    action_items: list[str | _StructuredActionItemModel] = Field(default_factory=list)
    due_at: str | None = None
    tags: list[str] = Field(default_factory=list)
    kind: str | None = None
    ambiguity_note: str | None = None


def _normalize_due_at(raw_due_at: Any, transcript: str = "") -> datetime | None:
    if not isinstance(raw_due_at, str):
        return None
    cleaned = raw_due_at.strip()
    if not cleaned or cleaned.lower() in {"null", "none"}:
        return None
    if transcript and _VAGUE_TIME_PATTERNS.search(transcript) and not _EXPLICIT_TIME_ANCHORS.search(transcript):
        return None
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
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
    if isinstance(raw_kind, str):
        cleaned = raw_kind.strip().lower()
        if cleaned in _VALID_NOTE_KINDS:
            return cleaned
        if cleaned == "event":
            return "task"
        if cleaned == "note":
            return "idea"
    if due_at is not None or action_items:
        return "task"
    return "idea"


def _normalize_structured_payload(
    data: dict[str, Any],
    fallback_transcript: str,
    existing_tags: list[str] | None = None,
    hint_kind: str | None = None,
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
    normalized_due_at = _normalize_due_at(validated.due_at, transcript=transcript)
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
    for item in existing_notes[:20]:
        note_id = str(item.get("id") or "").strip()
        title = str(item.get("title") or "").strip()
        tags = ", ".join(str(t) for t in (item.get("tags") or []) if t)
        date = str(item.get("date") or "").strip()
        lines.append(f'- id="{note_id}" | title="{title}" | tags=[{tags}] | date="{date}"')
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
        "Проанализируй заметку и верни JSON со следующими полями:\n"
        '- "target_note_id": UUID существующей заметки из [EXISTING_NOTES], если пользователь явно просит дополнить именно её или это продолжение похожего открытого списка, иначе null\n'
        f"{space_field_line}"
        '- "title": короткий заголовок до 60 символов от лица автора заметки\n'
        '- "summary": для kind="task" возвращай ""; для kind="idea" — ёмкое резюме сути (1-3 предложения) от лица автора (без «У пользователя...»)\n'
        '- "action_items": для kind="task" — чистый список пунктов/шагов (без выдуманных подзадач); для kind="idea" — только если автор явно назвал шаги\n'
        '- "due_at": ISO 8601 дата и время события/напоминания с часовым поясом из [CURRENT_TIME], если указано явно (не выдумывай из «скоро»/«потом»/«на следующей неделе»), иначе null\n'
        '- "tags": 1-4 коротких тега в нижнем регистре без # (например: ["работа", "идея", "дом", "покупки", "разработка"])\n'
        '- "kind": ровно одно из 2 значений: "task" (дело, список, напоминание) или "idea" (идея, мысль, заметка)\n'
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


async def transcribe_audio_with_ai(
    audio_bytes: bytes,
    filename: str = "note.webm",
    content_type: str | None = None,
) -> str:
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


async def call_gigachat_text(
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.1,
    max_tokens: int = 450,
) -> str:
    """Call GigaChat-3-Ultra for grounded free-text responses (e.g. FAQ assistant)."""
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


async def process_audio_with_ai(
    audio_bytes: bytes,
    filename: str = "note.webm",
    content_type: str | None = None,
    existing_tags: list[str] | None = None,
    custom_instructions: str | None = None,
    existing_notes: list[dict[str, Any]] | None = None,
    user_timezone: str | None = None,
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
        user_timezone=user_timezone,
    )
