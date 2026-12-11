"""Smart Knowledge Base services: semantic search, Q&A over user notes, note relations, and weekly digest."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import logging
import math
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Note, NoteStatus
from .ai_pipeline import call_gigachat_text
from .rag_service import tokenize
from .spaces_service import get_user_space_ids

logger = logging.getLogger(__name__)

ASK_NOTES_SYSTEM_PROMPT = (
    "Ты — персональный ассистент «По полочкам», отвечающий на вопросы пользователя по его собственной базе заметок.\n"
    "Отвечай кратко, структурированно и по делу на русском языке.\n"
    "СТРОГИЕ ПРАВИЛА:\n"
    "- Опирайся ТОЛЬКО на факты из блока [USER_NOTES].\n"
    "- Ссылайся на номера заметок в квадратных скобках, например [1] или [2].\n"
    "- Категорически запрещено выдумывать факты, даты или задачи, которых нет в заметках.\n"
    "- Если в заметках нет ответа на вопрос, честно скажи об этом."
)


async def load_user_notes_scope(
    db: AsyncSession,
    user_id: str | None,
    space_id: UUID | None = None,
    *,
    limit: int = 250,
) -> list[Note]:
    stmt = select(Note)
    if space_id is not None:
        stmt = stmt.where(Note.space_id == space_id)
    elif user_id:
        user_space_ids = await get_user_space_ids(db, user_id)
        personal_filter = (Note.space_id.is_(None)) & (
            or_(Note.created_by == user_id, Note.user_id == user_id)
        )
        if user_space_ids:
            stmt = stmt.where(or_(personal_filter, Note.space_id.in_(user_space_ids)))
        else:
            stmt = stmt.where(personal_filter)

    stmt = stmt.order_by(Note.recorded_at.desc(), Note.created_at.desc()).limit(limit)
    return list((await db.execute(stmt)).scalars().all())


def _note_search_text(note: Note) -> str:
    actions_text = " ".join(
        str(item.get("text") or "")
        for item in (note.action_items or [])
        if isinstance(item, dict)
    )
    tags_text = " ".join(str(t) for t in (note.tags or []))
    return " ".join(
        part
        for part in (
            note.title or "",
            note.summary or "",
            note.raw_transcript or "",
            actions_text,
            tags_text,
        )
        if part
    )


def rank_notes_by_query(
    notes: list[Note],
    query: str,
    *,
    top_k: int = 6,
) -> list[tuple[float, Note]]:
    query_tokens = tokenize(query)
    if not query_tokens or not notes:
        return []

    doc_tokens_list: list[list[str]] = []
    doc_freq: Counter[str] = Counter()
    for note in notes:
        tokens = tokenize(_note_search_text(note))
        doc_tokens_list.append(tokens)
        for tok in set(tokens):
            doc_freq[tok] += 1

    n_docs = len(notes)
    avg_len = sum(max(1, len(t)) for t in doc_tokens_list) / max(1, n_docs)
    k1 = 1.5
    b = 0.75

    scored: list[tuple[float, Note]] = []
    q_lower = query.strip().lower()

    for note, tokens in zip(notes, doc_tokens_list):
        if not tokens:
            continue
        tf = Counter(tokens)
        dl = len(tokens)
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

        title_lower = (note.title or "").lower()
        if q_lower and q_lower in title_lower:
            score += 1.5

        if score > 0:
            scored.append((score, note))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return scored[:top_k]


def _build_note_snippet(note: Note) -> str:
    text = (note.summary or note.raw_transcript or note.title or "").strip()
    if len(text) > 180:
        return text[:177].rstrip() + "…"
    return text


async def ask_notes_knowledge_base(
    db: AsyncSession,
    user_id: str | None,
    question: str,
    space_id: UUID | None = None,
) -> dict[str, Any]:
    cleaned = question.strip()
    if len(cleaned) < 2:
        raise ValueError("Введите вопрос (минимум 2 символа)")

    notes = await load_user_notes_scope(db, user_id, space_id=space_id, limit=250)
    ranked = rank_notes_by_query(notes, cleaned, top_k=6)

    if not ranked:
        return {
            "answer": "В ваших заметках пока не нашлось релевантных записей по этому вопросу.",
            "sources": [],
            "mode": "no_match",
        }

    sources = [
        {
            "id": note.id,
            "title": note.title or "Заметка",
            "recorded_at": note.recorded_at,
            "snippet": _build_note_snippet(note),
            "score": round(score, 3),
        }
        for score, note in ranked
    ]

    context_blocks: list[str] = []
    for idx, (_, note) in enumerate(ranked, start=1):
        date_str = note.recorded_at.date().isoformat() if note.recorded_at else ""
        tags_str = ", ".join(f"#{t}" for t in (note.tags or []))
        actions_str = "; ".join(
            f"[{'x' if a.get('done') else ' '}] {a.get('text')}"
            for a in (note.action_items or [])
            if isinstance(a, dict) and a.get("text")
        )
        body = (note.summary or note.raw_transcript or "").strip()
        if note.raw_transcript and note.raw_transcript.strip() not in body:
            body = f"{body}\nРасшифровка: {note.raw_transcript.strip()[:500]}".strip()
        block_lines = [
            f"[{idx}] {note.title or 'Заметка'} ({date_str}) {tags_str}".strip(),
            body[:700],
        ]
        if actions_str:
            block_lines.append(f"Задачи: {actions_str}")
        context_blocks.append("\n".join(block_lines))

    user_prompt = (
        "[USER_NOTES]\n"
        + "\n\n---\n\n".join(context_blocks)
        + f"\n\n[QUESTION]\n{cleaned}"
    )

    try:
        answer = await call_gigachat_text(
            system_prompt=ASK_NOTES_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.1,
            max_tokens=550,
        )
        return {
            "answer": answer,
            "sources": sources,
            "mode": "gigachat",
        }
    except Exception as exc:
        logger.warning("Knowledge base GigaChat call failed, using fallback: %s", exc)
        bullets = "\n".join(
            f"- [{idx}] {src['title']}: {src['snippet']}"
            for idx, src in enumerate(sources[:3], start=1)
        )
        return {
            "answer": f"Вот что нашлось в ваших заметках по запросу:\n{bullets}",
            "sources": sources,
            "mode": "extractive_fallback",
        }


async def find_related_notes(
    db: AsyncSession,
    target_note: Note,
    user_id: str | None,
    *,
    limit: int = 5,
) -> list[dict[str, Any]]:
    candidates = await load_user_notes_scope(
        db,
        user_id,
        space_id=target_note.space_id,
        limit=200,
    )
    others = [n for n in candidates if n.id != target_note.id]
    if not others:
        return []

    query_text = " ".join(
        part
        for part in (
            target_note.title or "",
            target_note.summary or "",
            " ".join(str(t) for t in (target_note.tags or [])),
            (target_note.raw_transcript or "")[:300],
        )
        if part
    )
    bm25_scores = {
        note.id: score
        for score, note in rank_notes_by_query(others, query_text, top_k=len(others))
    }

    target_tags = {str(t).strip().lower() for t in (target_note.tags or []) if str(t).strip()}
    scored: list[tuple[float, Note, list[str]]] = []

    for note in others:
        note_tags_map = {
            str(t).strip().lower(): str(t).strip()
            for t in (note.tags or [])
            if str(t).strip()
        }
        shared_tags = [
            note_tags_map[key]
            for key in sorted(target_tags & set(note_tags_map.keys()))
        ]
        score = bm25_scores.get(note.id, 0.0) + len(shared_tags) * 1.4
        if target_note.space_id and note.space_id == target_note.space_id:
            score += 0.3
        if score >= 0.8 or shared_tags:
            scored.append((score, note, shared_tags))

    scored.sort(key=lambda item: item[0], reverse=True)
    top_items = scored[:limit]
    # Хронология развития темы/проекта: от ранних идей к новым деталям и задачам
    top_items.sort(
        key=lambda item: item[1].recorded_at or item[1].created_at or datetime.min.replace(tzinfo=timezone.utc)
    )

    results: list[dict[str, Any]] = []
    for score, note, shared_tags in top_items:
        actions = [a for a in (note.action_items or []) if isinstance(a, dict)]
        open_tasks = sum(1 for a in actions if not a.get("done"))
        results.append(
            {
                "id": note.id,
                "title": note.title or "Заметка",
                "recorded_at": note.recorded_at,
                "snippet": _build_note_snippet(note),
                "shared_tags": shared_tags,
                "open_tasks_count": open_tasks,
                "total_tasks_count": len(actions),
                "score": round(score, 3),
            }
        )
    return results
