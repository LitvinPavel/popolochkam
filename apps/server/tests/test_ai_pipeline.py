from datetime import datetime, timezone

from app.services.ai_pipeline import (
    _build_text_prompt,
    _normalize_due_at,
    _normalize_structured_payload,
)
from app.worker import _merge_dict_items


def test_normalize_structured_payload_returns_empty_ai_questions_and_parses_due_at():
    target_id = "11111111-1111-1111-1111-111111111111"
    res = _normalize_structured_payload(
        {
            "title": "Встреча с командой",
            "summary": "Обсудить релиз завтра в 15:00",
            "action_items": ["Подготовить демо"],
            "ai_questions": ["Лишний вопрос, который должен игнорироваться"],
            "tags": ["работа"],
            "target_note_id": target_id,
            "due_at": "2026-12-02T15:00:00Z",
        },
        fallback_transcript="Встреча завтра в 15:00",
    )
    assert res["ai_questions"] == []
    assert res["target_note_id"] == target_id
    assert res["due_at"] == datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)


def test_normalize_due_at_handles_invalid_and_empty_values():
    assert _normalize_due_at(None) is None
    assert _normalize_due_at("null") is None
    assert _normalize_due_at("not-a-date") is None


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
    )
    assert "[CURRENT_TIME]" in prompt
    assert "[EXISTING_NOTES]" in prompt
    assert target_id in prompt
    assert "Список покупок" in prompt
    assert '"due_at"' in prompt
    assert "ai_prompts" not in prompt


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
