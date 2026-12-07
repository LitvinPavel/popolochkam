from datetime import datetime, timezone
import pytest

from app.auth import create_jwt_token, decode_jwt_token, hash_password, verify_password
from app.services import ai_pipeline
from app.services.ai_pipeline import (
    YANDEX_CHUNK_MAX_BYTES,
    YANDEX_PCM_BYTES_PER_SEC,
    _build_text_prompt,
    _guess_audio_mime,
    _normalize_due_at,
    _normalize_structured_payload,
    _split_pcm_chunks,
    transcribe_audio_with_ai,
)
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


def test_split_pcm_chunks_respects_29s_limit_and_sample_alignment():
    # 65 seconds -> 29s + 29s + 7s
    pcm_65s = b"\x01\x02" * (65 * YANDEX_PCM_BYTES_PER_SEC // 2)
    chunks = _split_pcm_chunks(pcm_65s)
    assert len(chunks) == 3
    assert len(chunks[0]) == YANDEX_CHUNK_MAX_BYTES
    assert len(chunks[1]) == YANDEX_CHUNK_MAX_BYTES
    assert len(chunks[2]) == 7 * YANDEX_PCM_BYTES_PER_SEC
    assert all(len(c) % 2 == 0 for c in chunks)

    # Odd chunk_size gets aligned down to even
    odd_chunks = _split_pcm_chunks(b"\x01\x02\x03\x04\x05\x06", chunk_size=5)
    assert [len(c) for c in odd_chunks] == [4, 2]

    # Tiny tail (< 0.1s) after full chunk is dropped
    tiny_tail = b"\x00" * (YANDEX_CHUNK_MAX_BYTES + 100)
    assert len(_split_pcm_chunks(tiny_tail)) == 1


@pytest.mark.asyncio
async def test_transcribe_audio_with_ai_splits_and_joins_chunks(monkeypatch):
    monkeypatch.setenv("YANDEX_SPEECHKIT_API_KEY", "test-yandex-key")
    # 60 seconds of PCM -> 3 chunks (29s, 29s, 2s)
    fake_pcm = b"\x01\x02" * (60 * YANDEX_PCM_BYTES_PER_SEC // 2)
    monkeypatch.setattr(ai_pipeline, "_convert_to_pcm_s16le", lambda _raw: fake_pcm)

    seen_sizes: list[int] = []
    responses = iter(["Первая часть", "", "третья часть"])

    class FakeResponse:
        def __init__(self, text: str) -> None:
            self._text = text

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, str]:
            return {"result": self._text}

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def post(self, url, headers=None, params=None, content=b""):
            seen_sizes.append(len(content))
            assert params["format"] == "lpcm"
            assert params["sampleRateHertz"] == "16000"
            return FakeResponse(next(responses))

    monkeypatch.setattr(ai_pipeline.httpx, "AsyncClient", FakeAsyncClient)

    transcript = await transcribe_audio_with_ai(b"WEBM_BYTES", filename="long.webm")
    assert transcript == "Первая часть третья часть"
    assert seen_sizes == [
        YANDEX_CHUNK_MAX_BYTES,
        YANDEX_CHUNK_MAX_BYTES,
        2 * YANDEX_PCM_BYTES_PER_SEC,
    ]
