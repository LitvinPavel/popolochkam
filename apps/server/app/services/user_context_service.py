"""Dynamic personal RAG context service isolated per user and per shared space."""

from __future__ import annotations

from collections import Counter
import logging
import math
import re
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Note, UserContextItem
from .ai_pipeline import _extract_json_object, call_gigachat_text
from .rag_service import tokenize

logger = logging.getLogger(__name__)

MAX_CONTEXT_ITEMS_PER_SCOPE = 80
ALLOWED_CATEGORIES = {"project", "person", "term", "preference", "topic"}

EXTRACT_CONTEXT_SYSTEM_PROMPT = (
    "Ты — модуль долговременной памяти приложения «По полочкам».\n"
    "Твоя задача — извлекать из заметки ТОЛЬКО устойчивые факты о мире пользователя "
    "(проекты, люди и их роли, рабочие термины/сокращения, постоянные предпочтения, регулярные темы).\n"
    "Отвечай строго валидным JSON вида {\"items\": [...]} без markdown-обёрток.\n"
    "СТРОГИЕ ПРАВИЛА:\n"
    "- Игнорируй одноразовые бытовые мелочи, текущие покупки и разовые напоминания "
    "(например: «купить молоко», «позвонить в 15:00», «вынести мусор»).\n"
    "- Не копируй сырой текст заметки целиком.\n"
    "- Если в заметке нет устойчивых фактов о проектах, людях, терминах или предпочтениях — верни {\"items\": []}.\n"
    "- Если факт относится к уже существующей записи из [KNOWN_TITLES], используй ТОЧНО её title, чтобы обновить запись, а не создавать дубль.\n"
    "- Возвращай не более 4 самых важных элементов.\n"
    "Формат каждого элемента:\n"
    "- category: одно из \"project\", \"person\", \"term\", \"preference\", \"topic\"\n"
    "- title: короткое название сущности (до 80 символов)\n"
    "- summary: 1–2 лаконичных предложения с сутью факта (до 240 символов)\n"
    "- keywords: 2–6 ключевых слов в нижнем регистре"
)


def _normalize_key(title: str) -> str:
    return re.sub(r"\s+", " ", title.strip().lower().replace("ё", "е"))


def _scope_filter(user_id: str | None, space_id: UUID | None):
    if space_id is not None:
        return UserContextItem.space_id == space_id
    owner_key = (user_id or "default").strip() or "default"
    return (UserContextItem.space_id.is_(None)) & (UserContextItem.user_id == owner_key)


def rank_context_items(
    query_text: str,
    items: list[UserContextItem],
    top_k: int = 5,
) -> list[UserContextItem]:
    """Rank isolated context items against query_text using lightweight BM25."""
    if not items or not query_text.strip():
        return []

    query_tokens = tokenize(query_text)
    if not query_tokens:
        return []

    tokenized_docs: list[list[str]] = []
    for item in items:
        kw_text = " ".join(str(k) for k in (item.keywords or []) if k)
        doc_text = f"{item.title} {item.title} {kw_text} {item.summary}"
        tokenized_docs.append(tokenize(doc_text))

    n_docs = len(items)
    avg_len = sum(max(1, len(toks)) for toks in tokenized_docs) / max(1, n_docs)

    doc_freq: Counter[str] = Counter()
    for toks in tokenized_docs:
        for tok in set(toks):
            doc_freq[tok] += 1

    k1 = 1.5
    b = 0.75
    scored: list[tuple[float, UserContextItem]] = []

    for item, doc_tokens in zip(items, tokenized_docs):
        if not doc_tokens:
            continue
        tf = Counter(doc_tokens)
        dl = len(doc_tokens)
        score = 0.0

        for qt in query_tokens:
            freq = tf.get(qt, 0)
            if freq == 0:
                for ct, c_freq in tf.items():
                    if len(qt) >= 4 and len(ct) >= 4 and (ct.startswith(qt[:4]) or qt.startswith(ct[:4])):
                        freq += 0.5 * c_freq
            if freq <= 0:
                continue
            df = doc_freq.get(qt, 1)
            idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
            denom = freq + k1 * (1.0 - b + b * (dl / avg_len))
            score += idf * ((freq * (k1 + 1.0)) / denom)

        title_lower = _normalize_key(item.title or "")
        for qt in query_tokens:
            if qt in title_lower:
                score += 0.4

        if score > 0:
            scored.append((score, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in scored[:top_k]]


async def retrieve_relevant_user_context(
    session: AsyncSession,
    query_text: str,
    user_id: str | None,
    space_id: UUID | None = None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Load strictly isolated context (personal OR shared space) and return top_k relevant items."""
    try:
        stmt = (
            select(UserContextItem)
            .where(_scope_filter(user_id, space_id))
            .order_by(UserContextItem.updated_at.desc())
            .limit(MAX_CONTEXT_ITEMS_PER_SCOPE)
        )
        items = list((await session.execute(stmt)).scalars().all())
    except Exception:
        logger.warning("Failed to load dynamic user context items")
        return []

    if not items:
        return []

    ranked = rank_context_items(query_text, items, top_k=top_k)
    return [
        {
            "category": item.category,
            "title": item.title,
            "summary": item.summary,
        }
        for item in ranked
    ]


def _normalize_extracted_items(raw_data: dict[str, Any]) -> list[dict[str, Any]]:
    raw_items = raw_data.get("items")
    if not isinstance(raw_items, list):
        return []

    cleaned: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    for entry in raw_items[:4]:
        if not isinstance(entry, dict):
            continue
        title = str(entry.get("title") or "").strip()[:120]
        summary = str(entry.get("summary") or "").strip()[:400]
        if not title or not summary:
            continue
        norm_title = _normalize_key(title)
        if norm_title in seen_titles:
            continue
        seen_titles.add(norm_title)

        category = str(entry.get("category") or "topic").strip().lower()
        if category not in ALLOWED_CATEGORIES:
            category = "topic"

        raw_kw = entry.get("keywords")
        keywords: list[str] = []
        if isinstance(raw_kw, list):
            for kw in raw_kw[:8]:
                s = str(kw or "").strip().lower().lstrip("#")
                if s and s not in keywords:
                    keywords.append(s)

        cleaned.append(
            {
                "category": category,
                "title": title,
                "summary": summary,
                "keywords": keywords,
            }
        )
    return cleaned


async def upsert_context_items(
    session: AsyncSession,
    extracted_items: list[dict[str, Any]],
    user_id: str | None,
    space_id: UUID | None,
    source_note_id: UUID | None,
) -> int:
    """Insert or update deduplicated context items within strict user/space isolation."""
    if not extracted_items:
        return 0

    owner_key = None if space_id is not None else ((user_id or "default").strip() or "default")
    existing_rows = list(
        (
            await session.execute(
                select(UserContextItem)
                .where(_scope_filter(user_id, space_id))
                .order_by(UserContextItem.updated_at.desc())
            )
        ).scalars().all()
    )
    by_norm_title = {_normalize_key(row.title): row for row in existing_rows}

    changed = 0
    for item in extracted_items:
        norm = _normalize_key(item["title"])
        existing = by_norm_title.get(norm)
        if existing is not None:
            existing.category = item["category"]
            existing.summary = item["summary"]
            merged_kw = list(dict.fromkeys([*(existing.keywords or []), *item["keywords"]]))[:8]
            existing.keywords = merged_kw
            existing.source_note_id = source_note_id
            changed += 1
        else:
            row = UserContextItem(
                user_id=owner_key,
                space_id=space_id,
                category=item["category"],
                title=item["title"],
                summary=item["summary"],
                keywords=item["keywords"],
                source_note_id=source_note_id,
            )
            session.add(row)
            by_norm_title[norm] = row
            changed += 1

    await session.flush()

    # Enforce cap per scope by pruning oldest rows beyond MAX_CONTEXT_ITEMS_PER_SCOPE
    all_rows = list(
        (
            await session.execute(
                select(UserContextItem)
                .where(_scope_filter(user_id, space_id))
                .order_by(UserContextItem.updated_at.desc())
            )
        ).scalars().all()
    )
    if len(all_rows) > MAX_CONTEXT_ITEMS_PER_SCOPE:
        stale_ids = [r.id for r in all_rows[MAX_CONTEXT_ITEMS_PER_SCOPE:]]
        await session.execute(delete(UserContextItem).where(UserContextItem.id.in_(stale_ids)))

    await session.commit()
    return changed


async def extract_and_update_user_context(
    session: AsyncSession,
    note: Note,
    actor_id: str | None,
) -> int:
    """Extract durable user/space context from a note via GigaChat and persist it."""
    note_text = "\n".join(
        part
        for part in [
            (note.title or "").strip(),
            (note.summary or "").strip(),
            (note.raw_transcript or "").strip(),
        ]
        if part
    ).strip()
    if len(note_text) < 15:
        return 0

    space_id = note.space_id
    owner_id = None if space_id is not None else (actor_id or note.created_by or note.user_id)

    try:
        existing_titles = list(
            (
                await session.execute(
                    select(UserContextItem.title)
                    .where(_scope_filter(owner_id, space_id))
                    .order_by(UserContextItem.updated_at.desc())
                    .limit(40)
                )
            ).scalars().all()
        )
        known_block = ", ".join(existing_titles) if existing_titles else "Нет"
        tags_str = ", ".join(str(t) for t in (note.tags or []) if t) or "Нет"
        user_prompt = (
            f"[KNOWN_TITLES]\n{known_block}\n\n"
            f"[NOTE_TAGS]\n{tags_str}\n\n"
            f"[NOTE_CONTENT]\n{note_text[:2500]}"
        )
        raw_reply = await call_gigachat_text(
            system_prompt=EXTRACT_CONTEXT_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.05,
            max_tokens=500,
        )
        parsed = _extract_json_object(raw_reply)
        extracted = _normalize_extracted_items(parsed)
        if not extracted:
            return 0
        return await upsert_context_items(
            session=session,
            extracted_items=extracted,
            user_id=owner_id,
            space_id=space_id,
            source_note_id=note.id,
        )
    except Exception as exc:
        logger.warning("Failed to extract dynamic context for note %s: %s", note.id, exc)
        return 0
