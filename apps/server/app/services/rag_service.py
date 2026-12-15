"""Lightweight RAG retrieval and GigaChat FAQ assistant for PoPoLochkam."""

from __future__ import annotations

from collections import Counter
import json
import logging
import math
from pathlib import Path
import re
import time
from typing import Any

from .ai_pipeline import call_gigachat_text
from .rate_limit import SlidingWindowRateLimiter

logger = logging.getLogger(__name__)

INDEX_PATH = Path(__file__).resolve().parent.parent / "data" / "rag_index.json"

MIN_QUESTION_LEN = 3
MAX_QUESTION_LEN = 400

STOP_WORDS = {
    "и", "в", "во", "не", "что", "он", "на", "я", "с", "со", "как", "а", "то",
    "все", "она", "так", "его", "но", "да", "ты", "к", "у", "же", "вы", "за",
    "бы", "по", "только", "ее", "мне", "было", "вот", "от", "меня", "еще",
    "нет", "о", "из", "ему", "теперь", "когда", "даже", "ну", "вдруг", "ли",
    "если", "уже", "или", "ни", "быть", "был", "него", "до", "вас", "нибудь",
    "для", "при", "про", "без", "под", "над", "это", "этот", "эта", "эти",
    "где", "можно", "ли", "как", "почему", "зачем", "сколько",
    "the", "and", "for", "with", "that", "this", "from", "are", "was",
}

FAQ_SYSTEM_PROMPT = (
    "Ты — встроенный помощник приложения «По полочкам».\n"
    "Отвечай пользователю кратко (2–5 предложений), понятно и по делу на русском языке.\n"
    "СТРОГИЕ ПРАВИЛА:\n"
    "- Используй ТОЛЬКО факты из переданного блока [CONTEXT].\n"
    "- Категорически запрещено выдумывать несуществующие функции, кнопки, настройки, тарифы или интеграции.\n"
    "- Если в [CONTEXT] нет ответа на вопрос, честно скажи, что в базе знаний приложения нет этой информации, "
    "и предложи уточнить вопрос по возможностям «По полочкам» (запись, офлайн-режим, AI-разбор, общие пространства, настройки).\n"
    "- Не упоминай внутренние файлы, JSON, названия переменных окружения или технические секреты."
)

_cached_index: dict[str, Any] | None = None

# Per-IP burst limit (4/min) and daily hard limit (30/day) to protect public FAQ endpoint
faq_rate_limiter = SlidingWindowRateLimiter(max_requests=4, window_seconds=60)
faq_daily_request_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=86400)

# Unauthenticated LLM budget: max 8 GigaChat answers/day per IP and 100/day globally;
# beyond that, fall back to zero-cost extractive answers from the local RAG index.
faq_daily_llm_ip_limiter = SlidingWindowRateLimiter(max_requests=8, window_seconds=86400)
faq_daily_llm_global_limiter = SlidingWindowRateLimiter(max_requests=100, window_seconds=86400)

_FAQ_CACHE_TTL_SEC = 3600.0
_FAQ_CACHE_MAX_ITEMS = 128
_faq_answer_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def normalize_token(token: str) -> str:
    t = token.lower().replace("ё", "е").strip()
    if len(t) <= 2 or t in STOP_WORDS:
        return ""
    if re.search(r"[а-я]", t) and len(t) > 4:
        for suffix in (
            "иями", "ями", "ами", "ого", "ему", "ому", "ыми", "ими",
            "ение", "ания", "ения", "ость", "ться", "ется", "ются",
            "иях", "ях", "ах", "ов", "ев", "ей", "ий", "ый", "ой",
            "ая", "ое", "ые", "ие", "ую", "юю", "ом", "ем", "им",
            "ам", "ям", "ть", "ет", "ут", "ют", "ат", "ят", "ла",
            "ли", "ло", "ия", "ие", "ию", "ка", "ки", "ку", "ке",
            "а", "я", "о", "е", "и", "у", "ю", "ы",
        ):
            if t.endswith(suffix) and len(t) - len(suffix) >= 3:
                t = t[: -len(suffix)]
                break
    elif re.search(r"[a-z]", t) and len(t) > 4:
        for suffix in ("ing", "tion", "ment", "ness", "ies", "es", "ed", "s"):
            if t.endswith(suffix) and len(t) - len(suffix) >= 3:
                t = t[: -len(suffix)]
                break
    return t


def tokenize(text: str) -> list[str]:
    raw = re.findall(r"[a-zA-Zа-яА-ЯёЁ0-9_-]{2,}", text.lower())
    return [norm for item in raw if (norm := normalize_token(item))]


def load_rag_index(force_reload: bool = False) -> dict[str, Any]:
    global _cached_index
    if _cached_index is not None and not force_reload:
        return _cached_index
    if not INDEX_PATH.is_file():
        logger.warning("RAG index file not found at %s", INDEX_PATH)
        _cached_index = {"chunks": []}
        return _cached_index
    data = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("chunks"), list):
        _cached_index = {"chunks": []}
        return _cached_index
    _cached_index = data
    return _cached_index


def retrieve_chunks(
    question: str,
    top_k: int = 4,
    index_data: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Retrieve top_k chunks using lightweight BM25 + prefix matching."""
    data = index_data if index_data is not None else load_rag_index()
    chunks = data.get("chunks") or []
    if not chunks:
        return []

    query_tokens = tokenize(question)
    if not query_tokens:
        return []

    n_docs = len(chunks)
    avg_len = sum(max(1, len(c.get("tokens") or [])) for c in chunks) / max(1, n_docs)

    doc_freq: Counter[str] = Counter()
    for c in chunks:
        for tok in set(c.get("tokens") or []):
            doc_freq[tok] += 1

    k1 = 1.5
    b = 0.75
    scored: list[tuple[float, dict[str, Any]]] = []

    for chunk in chunks:
        c_tokens = chunk.get("tokens") or []
        if not c_tokens:
            continue
        tf = Counter(c_tokens)
        dl = len(c_tokens)
        score = 0.0

        for qt in query_tokens:
            freq = tf.get(qt, 0)
            if freq == 0:
                # Soft prefix match for partial Russian/English stems
                for ct, c_freq in tf.items():
                    if len(qt) >= 4 and len(ct) >= 4 and (ct.startswith(qt[:4]) or qt.startswith(ct[:4])):
                        freq += 0.5 * c_freq
            if freq <= 0:
                continue
            df = doc_freq.get(qt, 1)
            idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
            denom = freq + k1 * (1.0 - b + b * (dl / avg_len))
            score += idf * ((freq * (k1 + 1.0)) / denom)

        section_lower = str(chunk.get("section") or "").lower()
        for qt in query_tokens:
            if qt in section_lower:
                score += 0.35

        if score > 0:
            scored.append((score, chunk))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item[1] for item in scored[:top_k]]


def _build_extractive_fallback(chunks: list[dict[str, Any]]) -> str:
    if not chunks:
        return (
            "В базе знаний «По полочкам» пока нет точного ответа на этот вопрос. "
            "Попробуйте спросить о голосовой записи, офлайн-синхронизации, AI-разборе, "
            "общих пространствах или настройках."
        )
    top = chunks[0]
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", str(top.get("text") or ""))
    text = re.sub(r"`([^`]+)`", r"\1", text)
    lines = [line.strip("- ").strip() for line in text.splitlines() if line.strip()]
    snippet = " ".join(lines[:3]).strip()
    if len(snippet) > 380:
        snippet = snippet[:377].rstrip() + "…"
    return f"{top.get('section', 'Справка')}: {snippet}"


async def answer_faq_question(
    question: str,
    client_ip: str | None = None,
) -> dict[str, Any]:
    cleaned = question.strip()
    if len(cleaned) < MIN_QUESTION_LEN:
        raise ValueError(f"Вопрос должен быть не короче {MIN_QUESTION_LEN} символов")
    if len(cleaned) > MAX_QUESTION_LEN:
        raise ValueError(f"Вопрос не должен превышать {MAX_QUESTION_LEN} символов")

    cache_key = re.sub(r"\s+", " ", cleaned.lower())
    now = time.monotonic()
    cached = _faq_answer_cache.get(cache_key)
    if cached is not None:
        ts, cached_res = cached
        if now - ts < _FAQ_CACHE_TTL_SEC:
            return dict(cached_res)
        _faq_answer_cache.pop(cache_key, None)

    chunks = retrieve_chunks(cleaned, top_k=4)
    if not chunks:
        return {
            "answer": _build_extractive_fallback([]),
            "sources": [],
            "mode": "no_match",
        }

    sources = [
        {
            "title": str(c.get("title") or ""),
            "section": str(c.get("section") or ""),
            "source": str(c.get("source") or ""),
        }
        for c in chunks[:3]
    ]

    if client_ip is not None:
        ip_allowed = faq_daily_llm_ip_limiter.allow(client_ip, now=now)
        global_allowed = faq_daily_llm_global_limiter.allow("__global__", now=now) if ip_allowed else False
        if not ip_allowed or not global_allowed:
            logger.info("FAQ LLM quota reached for ip=%s; serving extractive fallback", client_ip)
            return {
                "answer": _build_extractive_fallback(chunks),
                "sources": sources,
                "mode": "extractive_fallback",
            }

    context_blocks = [
        f"[{idx + 1}] {c.get('section', '')}\n{c.get('text', '')}"
        for idx, c in enumerate(chunks)
    ]
    user_prompt = (
        "[CONTEXT]\n"
        + "\n\n---\n\n".join(context_blocks)
        + f"\n\n[QUESTION]\n{cleaned}"
    )

    try:
        answer = await call_gigachat_text(
            system_prompt=FAQ_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.1,
            max_tokens=450,
        )
        result = {
            "answer": answer,
            "sources": sources,
            "mode": "gigachat",
        }
        if len(_faq_answer_cache) >= _FAQ_CACHE_MAX_ITEMS:
            oldest_key = next(iter(_faq_answer_cache))
            _faq_answer_cache.pop(oldest_key, None)
        _faq_answer_cache[cache_key] = (now, result)
        return dict(result)
    except Exception as exc:
        logger.warning("FAQ GigaChat call failed, using extractive fallback: %s", exc)
        return {
            "answer": _build_extractive_fallback(chunks),
            "sources": sources,
            "mode": "extractive_fallback",
        }
