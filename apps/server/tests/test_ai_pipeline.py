from datetime import datetime, timezone
import struct

from app.auth import create_jwt_token, decode_jwt_token, hash_password, verify_password
from app.services.ai_pipeline import (
    DEFAULT_GIGACHAT_MAX_TOKENS,
    DEFAULT_GIGACHAT_TEMPERATURE,
    MAX_CUSTOM_INSTRUCTIONS_CHARS,
    MAX_EXISTING_TAGS_IN_PROMPT,
    MAX_TRANSCRIPT_CHARS,
    SYSTEM_PROMPT,
    YANDEX_PCM_BYTES_PER_SEC,
    _build_system_prompt,
    _build_text_prompt,
    _compact_existing_tags,
    _guess_audio_mime,
    _normalize_due_at,
    _normalize_structured_payload,
    _normalize_tags,
    _split_pcm_chunks,
)
from app.services.rate_limit import SlidingWindowRateLimiter
from app.worker import _merge_dict_items


def test_normalize_structured_payload_returns_empty_ai_questions_and_parses_due_at():
    target_id = "11111111-1111-1111-1111-111111111111"
    res = _normalize_structured_payload(
        {
            "title": "Встреча с командой",
            "summary": "Обсудить релиз завтра в 15:00",
            "action_items": ["Подготовить демо"],
            "tags": ["работа"],
            "target_note_id": target_id,
            "due_at": "2026-12-02T15:00:00Z",
        },
        fallback_transcript="Встреча завтра в 15:00",
    )
    assert res["ai_questions"] == []
    assert res["target_note_id"] == target_id
    assert res["due_at"] == datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)
    assert res["kind"] == "event"


def test_normalize_structured_payload_infers_kind_when_missing():
    res_task = _normalize_structured_payload(
        {"title": "Дела", "action_items": ["Купить молоко"], "tags": []},
        fallback_transcript="Купить молоко",
    )
    assert res_task["kind"] == "task"

    res_idea = _normalize_structured_payload(
        {"title": "Мысль", "action_items": [], "tags": ["идея"]},
        fallback_transcript="Идея для стартапа",
    )
    assert res_idea["kind"] == "idea"

    res_note = _normalize_structured_payload(
        {"title": "Заметка", "action_items": [], "tags": ["работа"]},
        fallback_transcript="Просто факт",
    )
    assert res_note["kind"] == "note"


def test_normalize_due_at_handles_invalid_and_empty_values():
    assert _normalize_due_at(None) is None
    assert _normalize_due_at("null") is None
    assert _normalize_due_at("not-a-date") is None


def test_normalize_due_at_rejects_unanchored_and_clamps_night_hours():
    # Без явной даты/времени в тексте напоминание не ставится
    assert (
        _normalize_due_at(
            "2026-12-15T23:59:00+03:00",
            transcript="нужно не забыть передать показания счётчика",
        )
        is None
    )
    # Если названа только дата без часа — ночное 23:59 сдвигается на 10:00
    shifted = _normalize_due_at(
        "2026-12-16T23:59:00+03:00",
        transcript="завтра передать показания счётчика",
    )
    assert shifted is not None
    assert shifted.hour == 10 and shifted.minute == 0

    # Если ночной час назван явно — сохраняем как есть
    explicit_night = _normalize_due_at(
        "2026-12-15T23:30:00+03:00",
        transcript="встретить поезд сегодня в 23:30",
    )
    assert explicit_night is not None
    assert explicit_night.hour == 23 and explicit_night.minute == 30


def test_normalize_tags_strips_generic_structural_tags():
    tags = _normalize_tags(["дела", "Коммуналка", "задача", "дом", "идея", "#семья"])
    assert tags == ["коммуналка", "дом", "семья"]


def test_build_text_prompt_includes_existing_notes_and_current_time():
    target_id = "11111111-1111-1111-1111-111111111111"
    prompt = _build_text_prompt(
        "Допиши в список покупок хлеб и сыр",
        existing_notes=[
            {
                "id": target_id,
                "title": "Список покупок",
                "tags": ["покупки"],
                "date": "2026-12-01",
            }
        ],
        user_timezone="Europe/Moscow",
    )
    assert "[CURRENT_TIME]" in prompt
    assert "(Europe/Moscow)" in prompt
    assert "[EXISTING_NOTES]" in prompt
    assert target_id in prompt
    assert "Список покупок" in prompt
    assert '"due_at"' in prompt
    assert "КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО додумывать" in SYSTEM_PROMPT


def test_split_pcm_chunks_prefers_silence_pause():
    loud_sample = struct.pack("<h", 8000)
    quiet_sample = struct.pack("<h", 0)
    sec_loud = loud_sample * 16_000
    sec_quiet = quiet_sample * 8_000
    pcm = (sec_loud * 26) + sec_quiet + (sec_loud * 6)

    chunks = _split_pcm_chunks(pcm)
    assert len(chunks) == 2
    assert len(chunks[0]) <= 29 * YANDEX_PCM_BYTES_PER_SEC
    assert 25.9 * YANDEX_PCM_BYTES_PER_SEC <= len(chunks[0]) <= 26.6 * YANDEX_PCM_BYTES_PER_SEC


def test_guess_audio_mime():
    assert _guess_audio_mime("voice.ogg", None) == "audio/ogg"
    assert _guess_audio_mime("voice.webm", "audio/webm;codecs=opus") == "audio/webm"
    assert _guess_audio_mime("voice.mp3", None) == "audio/mpeg"


def test_local_password_and_jwt_roundtrip():
    hashed = hash_password("secret123")
    assert verify_password("secret123", hashed) is True
    assert verify_password("wrong", hashed) is False

    token, _ = create_jwt_token("user-1", "test@example.com", token_type="access")
    payload = decode_jwt_token(token, expected_type="access")
    assert payload["sub"] == "user-1"
    assert payload["email"] == "test@example.com"


def test_merge_dict_items_deduplicates_action_items():
    existing = [{"id": "a-1", "text": "Купить молоко", "done": True}]
    incoming = [
        {"id": "a-2", "text": "купить молоко", "done": False},
        {"id": "a-3", "text": "Купить хлеб", "done": False},
    ]
    merged = _merge_dict_items(existing, incoming, limit=12)
    assert len(merged) == 2
    assert merged[0]["done"] is True
    assert merged[1]["text"] == "Купить хлеб"


def test_gigachat_limits_and_prompt_bounds():
    assert 600 <= DEFAULT_GIGACHAT_MAX_TOKENS <= 800
    assert 0.0 <= DEFAULT_GIGACHAT_TEMPERATURE <= 0.2

    many_tags = [f"#Tag{i}" for i in range(35)] + ["tag0", "  "]
    compact = _compact_existing_tags(many_tags)
    assert len(compact) == MAX_EXISTING_TAGS_IN_PROMPT
    assert compact[0] == "tag0"
    assert compact[-1] == f"tag{MAX_EXISTING_TAGS_IN_PROMPT - 1}"

    long_transcript = "а" * (MAX_TRANSCRIPT_CHARS + 500)
    prompt = _build_text_prompt(long_transcript, existing_tags=many_tags)
    assert "tag20" not in prompt
    assert "[текст сокращён для лимита токенов]" in prompt

    long_instructions = "б" * (MAX_CUSTOM_INSTRUCTIONS_CHARS + 300)
    sys_prompt = _build_system_prompt(long_instructions)
    assert len(sys_prompt) < len(SYSTEM_PROMPT) + MAX_CUSTOM_INSTRUCTIONS_CHARS + 300


def test_sliding_window_rate_limiter():
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    assert limiter.allow("user-1", now=100.0) is True
    assert limiter.allow("user-1", now=110.0) is True
    assert limiter.allow("user-1", now=120.0) is False
    assert limiter.allow("user-2", now=120.0) is True
    assert limiter.allow("user-1", now=161.0) is True


def test_normalize_due_at_uses_user_timezone_for_naive_and_mislabelled_utc():
    # Наивное время от LLM должно привязываться к часовому поясу пользователя, а не к UTC
    naive_dt = _normalize_due_at(
        "2026-12-25T09:00:00",
        transcript="нужно забрать Нокса у бабушки завтра в 9:00 утра",
        user_timezone="Europe/Moscow",
    )
    assert naive_dt is not None
    assert naive_dt.hour == 9 and naive_dt.minute == 0
    assert naive_dt.utcoffset().total_seconds() == 3 * 3600

    # Если LLM ошибочно добавил Z к явному локальному времени 9:00 — не сдвигаем на 12:00 MSK
    utc_labelled_dt = _normalize_due_at(
        "2026-12-25T09:00:00Z",
        transcript="нужно забрать Нокса у бабушки завтра в 9:00 утра",
        user_timezone="Europe/Moscow",
    )
    assert utc_labelled_dt is not None
    assert utc_labelled_dt.hour == 9 and utc_labelled_dt.minute == 0
    assert utc_labelled_dt.utcoffset().total_seconds() == 3 * 3600


def test_normalize_structured_payload_forces_task_when_due_at_or_actions_present():
    res = _normalize_structured_payload(
        {
            "kind": "idea",
            "title": "Забрать Нокса у бабушки",
            "summary": "Нужно не забыть забрать Нокса у бабушки в назначенное время.",
            "action_items": ["Забрать Нокса у бабушки"],
            "due_at": "2026-12-25T09:00:00Z",
            "tags": ["семья", "дети"],
        },
        fallback_transcript="нужно забрать Нокса у бабушки завтра в 9:00 утра",
        user_timezone="Europe/Moscow",
    )
    assert res["kind"] == "task"
    assert res["summary"] == ""
    assert res["due_at"] is not None
    assert res["due_at"].hour == 9 and res["due_at"].minute == 0
    assert res["due_at"].utcoffset().total_seconds() == 3 * 3600
