import pytest

from app.routers.notes import MAX_AUDIO_UPLOAD_BYTES, _sanitize_audio_filename
from app.services.ai_pipeline import (
    _normalize_due_at,
    _normalize_structured_payload,
    _normalize_target_note_id,
    structure_text_with_ai,
)


def test_vague_phrases_never_produce_due_at():
    assert _normalize_due_at("2026-12-20T10:00:00Z", "Надо сделать это на следующей неделе") is None
    assert _normalize_due_at("2026-12-20T10:00:00Z", "Позвонить маме скоро") is None
    assert _normalize_due_at("2026-12-20T10:00:00Z", "Разобрать гараж потом") is None
    # Explicit anchor keeps due_at
    dt = _normalize_due_at("2026-12-12T15:00:00Z", "Встреча завтра в 15:00")
    assert dt is not None
    assert dt.hour == 15


def test_ambiguity_note_and_negation_preserved():
    res = _normalize_structured_payload(
        {
            "title": "Список покупок",
            "summary": "Не покупать молоко, возможно взять сыр",
            "action_items": ["Не покупать молоко", "Возможно взять сыр"],
            "tags": ["покупки"],
            "ambiguity_note": "Уточнить, какой именно сыр нужен",
        },
        fallback_transcript="Не покупать молоко, возможно взять сыр",
    )
    assert len(res["ai_questions"]) == 1
    assert res["ai_questions"][0]["text"] == "Уточнить, какой именно сыр нужен"
    assert res["ai_questions"][0]["resolved"] is False
    assert "Не покупать молоко" in res["action_items"][0]["text"]


@pytest.mark.asyncio
async def test_structure_text_falls_back_on_invalid_json(monkeypatch):
    monkeypatch.setenv("GIGACHAT_AUTH_KEY", "dummy-key")

    async def fake_call_gigachat(*args, **kwargs):
        raise ValueError("AI response is not a valid JSON object")

    monkeypatch.setattr("app.services.ai_pipeline._call_gigachat_json", fake_call_gigachat)

    res = await structure_text_with_ai("Купить хлеб и не забыть ключи")
    assert res["raw_transcript"] == "Купить хлеб и не забыть ключи"
    assert res["title"] == "Купить хлеб и не забыть ключи"
    assert len(res["ai_questions"]) == 1
    assert "вручную" in res["ai_questions"][0]["text"]


def test_target_note_id_rejects_invalid_uuid():
    assert _normalize_target_note_id("not-a-uuid") is None
    assert _normalize_target_note_id("null") is None


def test_audio_upload_limit_and_filename_sanitization():
    assert MAX_AUDIO_UPLOAD_BYTES >= 25 * 1024 * 1024
    sanitized = _sanitize_audio_filename("../../etc/passwd", "voice.ogg")
    assert ".." not in sanitized
    assert sanitized.endswith(".ogg")
