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
from .ai_pipeline import _GENERIC_STRUCTURAL_TAGS, call_gigachat_text
from .rag_service import tokenize
from .spaces_service import get_user_space_ids

logger = logging.getLogger(__name__)

ASK_NOTES_SYSTEM_PROMPT = (
    "Ты — умный персональный ассистент «По полочкам», отвечающий на вопросы пользователя по его заметкам и делам.\n"
    "Отвечай кратко, структурированно и по делу на русском языке.\n"
    "ПОНИМАНИЕ СМЫСЛА:\n"
    "- Понимай разговорные синонимы: «дела», «задачи», «что сделать», «что из открытого», «что висит» означают незавершённые пункты [ ] и записи типа kind=task.\n"
    "- «Идеи», «мысли», «задумки» означают записи типа kind=idea.\n"
    "- Учитывай [CURRENT_TIME] при вопросах про «сегодня», «завтра», «на неделе» и сроки due_at.\n"
    "СТРОГИЕ ПРАВИЛА:\n"
    "- Опирайся ТОЛЬКО на факты из блока [USER_NOTES].\n"
    "- Ссылайся на номера заметок в квадратных скобках, например [1] или [2].\n"
    "- Категорически запрещено выдумывать факты, даты или задачи, которых нет в заметках.\n"
    "- Если подходящих записей действительно нет, честно скажи об этом."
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


_OPEN_TASKS_INTENT = (
    "открыт", "задач", "дел", "сделат", "выполн", "активн", "незаверш",
    "висит", "надо", "нужно", "поручен", "план", "список",
)
_DONE_TASKS_INTENT = ("выполнен", "сделан", "закрыт", "готов")
_IDEAS_INTENT = ("иде", "мысл", "задум", "проект", "инсайт", "заметк")
_SCHEDULE_INTENT = ("срок", "дедлайн", "напоминан", "сегодня", "завтра", "недел", "календар", "когда", "время")


def _select_intent_notes(notes: list[Note], question: str) -> list[tuple[float, Note]]:
    q = question.strip().lower()
    wants_open = any(stem in q for stem in _OPEN_TASKS_INTENT)
    wants_done = any(stem in q for stem in _DONE_TASKS_INTENT)
    wants_ideas = any(stem in q for stem in _IDEAS_INTENT)
    wants_schedule = any(stem in q for stem in _SCHEDULE_INTENT)

    bm25_ranked = rank_notes_by_query(notes, question, top_k=10)
    scores_by_id: dict[Any, float] = {note.id: score for score, note in bm25_ranked}
    notes_by_id: dict[Any, Note] = {note.id: note for note in notes}

    for note in notes:
        bonus = 0.0
        actions = [a for a in (note.action_items or []) if isinstance(a, dict) and a.get("text")]
        has_open = any(not a.get("done") for a in actions)
        has_done = any(a.get("done") for a in actions)
        if wants_open and (has_open or note.kind == "task"):
            bonus += 2.2 if has_open else 1.2
        if wants_done and has_done:
            bonus += 2.0
        if wants_ideas and note.kind == "idea":
            bonus += 1.8
        if wants_schedule and note.due_at is not None:
            bonus += 2.0
        if bonus > 0:
            scores_by_id[note.id] = scores_by_id.get(note.id, 0.0) + bonus

    ranked = [
        (score, notes_by_id[nid])
        for nid, score in sorted(scores_by_id.items(), key=lambda kv: kv[1], reverse=True)
        if nid in notes_by_id
    ][:10]

    # Если по ключевым словам/намерениям нашлось мало заметок — добавляем свежие заметки для семантического разбора LLM
    if len(ranked) < 8:
        seen = {note.id for _, note in ranked}
        for note in notes:
            if note.id in seen:
                continue
            ranked.append((0.1, note))
            seen.add(note.id)
            if len(ranked) >= 12:
                break

    return ranked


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
    if not notes:
        return {
            "answer": "У вас пока нет сохранённых заметок.",
            "sources": [],
            "mode": "no_match",
        }

    ranked = _select_intent_notes(notes, cleaned)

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
        kind_label = "дело" if note.kind == "task" else "идея"
        due_str = f" | срок: {note.due_at.isoformat()}" if note.due_at else ""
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
            f"[{idx}] {note.title or 'Заметка'} ({kind_label}, {date_str}{due_str}) {tags_str}".strip(),
            body[:700],
        ]
        if actions_str:
            block_lines.append(f"Задачи: {actions_str}")
        context_blocks.append("\n".join(block_lines))

    now_str = datetime.now(timezone.utc).isoformat()
    user_prompt = (
        f"[CURRENT_TIME]\n{now_str}\n\n"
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
            for idx, src in enumerate(sources[:4], start=1)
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

    meaningful_target_tags = [
        str(t).strip()
        for t in (target_note.tags or [])
        if str(t).strip() and str(t).strip().lower() not in _GENERIC_STRUCTURAL_TAGS
    ]
    query_text = " ".join(
        part
        for part in (
            target_note.title or "",
            target_note.summary or "",
            " ".join(meaningful_target_tags),
            (target_note.raw_transcript or "")[:300],
        )
        if part
    )
    bm25_scores = {
        note.id: score
        for score, note in rank_notes_by_query(others, query_text, top_k=len(others))
    }

    target_tags = {t.lower() for t in meaningful_target_tags}
    scored: list[tuple[float, Note, list[str]]] = []

    for note in others:
        note_tags_map = {
            str(t).strip().lower(): str(t).strip()
            for t in (note.tags or [])
            if str(t).strip() and str(t).strip().lower() not in _GENERIC_STRUCTURAL_TAGS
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


WEEKLY_DIGEST_SYSTEM_PROMPT = (
    "Ты — персональный ассистент «По полочкам», составляющий краткий еженедельный обзор заметок.\n"
    "Напиши 2–3 предложения об итогах недели и 2–3 конкретные рекомендации, какие идеи из [WEEK_NOTES] стоит развить.\n"
    "Опирайся ТОЛЬКО на факты из [WEEK_NOTES], ссылайся на заметки в квадратных скобках, например [1], [2].\n"
    "Пиши живо, по-деловому, без воды."
)


async def build_weekly_digest(
    db: AsyncSession,
    user_id: str | None,
    space_id: UUID | None = None,
    *,
    days: int = 7,
    personal_only: bool = False,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)

    notes = await load_user_notes_scope(db, user_id, space_id=space_id, limit=250)
    if personal_only:
        notes = [n for n in notes if n.space_id is None]

    period_notes: list[Note] = []
    for note in notes:
        dt = note.recorded_at or note.created_at
        if dt is None:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt >= cutoff:
            period_notes.append(note)

    tag_counter: Counter[str] = Counter()
    open_tasks: list[dict[str, Any]] = []
    completed_tasks_count = 0
    ideas_count = 0

    for note in period_notes:
        tags = [str(t).strip() for t in (note.tags or []) if str(t).strip()]
        for tag in tags:
            tag_counter[tag] += 1
        lower_tags = {t.lower() for t in tags}
        if "идея" in lower_tags or "проект" in lower_tags or "мысль" in lower_tags:
            ideas_count += 1

        for item in (note.action_items or []):
            if not isinstance(item, dict) or not item.get("text"):
                continue
            if item.get("done"):
                completed_tasks_count += 1
            else:
                open_tasks.append(
                    {
                        "note_id": note.id,
                        "note_title": note.title or "Заметка",
                        "text": str(item.get("text")),
                        "recorded_at": note.recorded_at or note.created_at or now,
                    }
                )

    if ideas_count == 0 and period_notes:
        ideas_count = sum(
            1
            for n in period_notes
            if not (n.action_items or [])
        )

    top_topics = [
        {"tag": tag, "count": count}
        for tag, count in tag_counter.most_common(5)
    ]

    highlight_notes = [
        {
            "id": note.id,
            "title": note.title or "Заметка",
            "recorded_at": note.recorded_at or note.created_at or now,
            "snippet": _build_note_snippet(note),
            "tags": [str(t) for t in (note.tags or [])[:4]],
        }
        for note in period_notes[:6]
    ]

    if not period_notes:
        return {
            "period_days": days,
            "period_start": cutoff,
            "period_end": now,
            "total_notes": 0,
            "ideas_count": 0,
            "open_tasks_count": 0,
            "completed_tasks_count": 0,
            "top_topics": [],
            "open_tasks": [],
            "highlight_notes": [],
            "ai_summary": f"За последние {days} дн. новых заметок пока не было.",
            "mode": "empty",
        }

    context_blocks: list[str] = []
    for idx, note in enumerate(period_notes[:12], start=1):
        date_str = note.recorded_at.date().isoformat() if note.recorded_at else ""
        tags_str = ", ".join(f"#{t}" for t in (note.tags or []))
        body = (note.summary or note.raw_transcript or "")[:320]
        context_blocks.append(f"[{idx}] {note.title or 'Заметка'} ({date_str}) {tags_str}\n{body}".strip())

    user_prompt = (
        f"[STATS]\nЗаметок: {len(period_notes)}, идей: {ideas_count}, "
        f"открытых задач: {len(open_tasks)}, выполнено: {completed_tasks_count}.\n\n"
        "[WEEK_NOTES]\n" + "\n\n---\n\n".join(context_blocks)
    )

    ai_summary = ""
    mode = "gigachat"
    try:
        ai_summary = await call_gigachat_text(
            system_prompt=WEEKLY_DIGEST_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.2,
            max_tokens=420,
        )
    except Exception as exc:
        logger.warning("Weekly digest GigaChat failed, using fallback: %s", exc)
        mode = "heuristic_fallback"
        topics_str = ", ".join(f"#{t['tag']}" for t in top_topics[:3])
        parts = [f"За последние {days} дн. добавлено заметок: {len(period_notes)} (идей: {ideas_count})."]
        if topics_str:
            parts.append(f"Чаще всего встречались темы: {topics_str}.")
        if open_tasks:
            parts.append(f"Осталось незавершённых задач: {len(open_tasks)} — стоит начать с «{open_tasks[0]['text']}».")
        ai_summary = " ".join(parts)

    return {
        "period_days": days,
        "period_start": cutoff,
        "period_end": now,
        "total_notes": len(period_notes),
        "ideas_count": ideas_count,
        "open_tasks_count": len(open_tasks),
        "completed_tasks_count": completed_tasks_count,
        "top_topics": top_topics,
        "open_tasks": open_tasks[:12],
        "highlight_notes": highlight_notes,
        "ai_summary": ai_summary,
        "mode": mode,
    }
