from app.services.ai_pipeline import (
    _build_text_prompt,
    _normalize_structured_payload,
)
from app.worker import _merge_dict_items


def test_normalize_structured_payload_supports_empty_and_filled_ai_prompts():
    empty_res = _normalize_structured_payload(
        {
            "title": "Купить молоко",
            "summary": "Зайти в магазин за молоком",
            "action_items": ["Купить молоко"],
            "ai_prompts": [],
            "tags": ["покупки"],
        },
        fallback_transcript="Купить молоко",
    )
    assert empty_res["ai_prompts"] == []
    assert empty_res["ai_questions"] == []

    filled_res = _normalize_structured_payload(
        {
            "title": "Сравнение хранилищ для По полочкам",
            "summary": "Нужно сравнить варианты хранения аудио для приложения По полочкам",
            "action_items": [],
            "ai_prompts": [
                "Сравни Supabase Storage и Cloudflare R2 для хранения аудио в приложении По полочкам.",
                "Составь чек-лист для [вписать: название сервиса]",
                "Третий лишний промпт, который должен быть обрезан лимитом в 2 элемента",
            ],
            "tags": ["разработка"],
        },
        fallback_transcript="Сравнение хранилищ",
    )
    assert len(filled_res["ai_prompts"]) == 1
    assert "По полочкам" in filled_res["ai_prompts"][0]["text"]
    assert filled_res["ai_questions"] == filled_res["ai_prompts"]


def test_build_text_prompt_includes_target_note_for_append():
    target_id = "11111111-1111-1111-1111-111111111111"
    prompt = _build_text_prompt(
        "Добавить ещё хлеб и сыр",
        target_note_context={
            "id": target_id,
            "title": "Список покупок",
            "summary": "Купить молоко и яйца",
            "tags": ["покупки"],
            "action_items": [{"id": "a-1", "text": "Купить молоко", "done": False}],
        },
    )
    assert "[TARGET_NOTE_FOR_APPEND]" in prompt
    assert target_id in prompt
    assert "Список покупок" in prompt
    assert "Купить молоко" in prompt
    assert "[EXISTING_NOTES]" not in prompt

    normalized = _normalize_structured_payload(
        {
            "title": "Список покупок",
            "summary": "Купить молоко, яйца, хлеб и сыр",
            "action_items": ["Купить хлеб", "Купить сыр"],
            "ai_prompts": [],
            "tags": ["покупки"],
        },
        fallback_transcript="Добавить ещё хлеб и сыр",
        explicit_target_note_id=target_id,
    )
    assert normalized["target_note_id"] == target_id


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
