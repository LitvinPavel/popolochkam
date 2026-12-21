"""Second Brain service: two-tier memory (index.md + topic chunks), notes retrieval, and chat."""

from __future__ import annotations

import json
import logging
import re
from typing import Any
from uuid import UUID

from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import BrainMemoryFile, Note
from .ai_pipeline import gemini_generate_content_with_meta
from .rag_service import tokenize

logger = logging.getLogger(__name__)

INDEX_SLUG = "index.md"
AUTO_INDEX_START = "<!-- AUTO_INDEX_START -->"
AUTO_INDEX_END = "<!-- AUTO_INDEX_END -->"

DEFAULT_INDEX_CONTENT = (
    "# Карта знаний (index.md)\n\n"
    "Этот файл всегда передаётся ассистенту в каждом чате. "
    "Запишите сюда общие правила общения, главные цели и стиль ответов.\n\n"
    f"{AUTO_INDEX_START}\n"
    "## Файлы памяти\n"
    "_Пока нет тематических файлов памяти._\n"
    f"{AUTO_INDEX_END}\n"
)

_MEMORY_SUGGESTION_RE = re.compile(
    r"```memory_suggestion\s*(\{[\s\S]*?\})\s*```",
    flags=re.IGNORECASE,
)


def normalize_memory_slug(raw_slug: str) -> str:
    cleaned = (raw_slug or "").strip().lower().replace("\\", "/")
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = re.sub(r"[^a-z0-9а-яё/_.-]+", "", cleaned)
    cleaned = cleaned.strip("/.")
    if not cleaned:
        cleaned = "topics/note.md"
    if not cleaned.endswith(".md"):
        cleaned = f"{cleaned}.md"
    return cleaned[:120]


def _render_auto_index_block(chunks: list[BrainMemoryFile]) -> str:
    lines = [AUTO_INDEX_START, "## Файлы памяти (верхний уровень)"]
    if not chunks:
        lines.append("_Пока нет тематических файлов памяти._")
    else:
        sub_counts: dict[str, int] = {}
        top_level: list[BrainMemoryFile] = []
        for ch in chunks:
            parts = ch.slug.split("/")
            if len(parts) <= 2:
                top_level.append(ch)
            else:
                parent_hub = "/".join(parts[:-1]) + ".md"
                sub_counts[parent_hub] = sub_counts.get(parent_hub, 0) + 1
        if not top_level:
            top_level = list(chunks)
        for ch in sorted(top_level, key=lambda c: c.slug)[:40]:
            desc_text = (ch.description or "").strip()
            cnt = sub_counts.get(ch.slug, 0)
            extra = f" (+{cnt} подтем)" if cnt else ""
            suffix = f" — {desc_text}" if desc_text else ""
            lines.append(f"- `{ch.slug}` ({ch.title}){extra}{suffix}")
        extra_total = len(chunks) - len(top_level)
        if extra_total > 0 and not sub_counts:
            lines.append(f"_+ ещё {extra_total} вложенных файлов._")
    lines.append(AUTO_INDEX_END)
    return "\n".join(lines)


def _merge_index_content(current_content: str, chunks: list[BrainMemoryFile]) -> str:
    block = _render_auto_index_block(chunks)
    text = (current_content or "").strip()
    if not text:
        return DEFAULT_INDEX_CONTENT.replace(
            f"{AUTO_INDEX_START}\n## Файлы памяти\n_Пока нет тематических файлов памяти._\n{AUTO_INDEX_END}",
            block,
        )
    if AUTO_INDEX_START in text and AUTO_INDEX_END in text:
        pattern = re.compile(
            re.escape(AUTO_INDEX_START) + r"[\s\S]*?" + re.escape(AUTO_INDEX_END)
        )
        return pattern.sub(block, text, count=1)
    return f"{text}\n\n{block}\n"


async def ensure_index_file(db: AsyncSession, user_id: str) -> BrainMemoryFile:
    stmt = select(BrainMemoryFile).where(
        BrainMemoryFile.user_id == user_id,
        BrainMemoryFile.is_index.is_(True),
    )
    index_file = (await db.execute(stmt)).scalar_one_or_none()
    if index_file is None:
        index_file = BrainMemoryFile(
            user_id=user_id,
            slug=INDEX_SLUG,
            title="Карта знаний (index.md)",
            description="Главные правила и оглавление всех тематических файлов памяти",
            content=DEFAULT_INDEX_CONTENT,
            is_index=True,
        )
        db.add(index_file)
        await db.flush()
    return index_file


async def sync_index_file(db: AsyncSession, user_id: str) -> BrainMemoryFile:
    index_file = await ensure_index_file(db, user_id)
    chunks = list(
        (
            await db.execute(
                select(BrainMemoryFile).where(
                    BrainMemoryFile.user_id == user_id,
                    BrainMemoryFile.is_index.is_(False),
                )
            )
        )
        .scalars()
        .all()
    )
    index_file.content = _merge_index_content(index_file.content, chunks)
    await db.flush()
    return index_file


def select_relevant_chunks(
    query: str,
    chunks: list[BrainMemoryFile],
    top_k: int = 4,
) -> list[BrainMemoryFile]:
    query_tokens = set(tokenize(query))
    if not query_tokens or not chunks:
        return []

    scored: list[tuple[float, BrainMemoryFile]] = []
    for chunk in chunks:
        hay_title = f"{chunk.slug} {chunk.title} {chunk.description}"
        title_tokens = set(tokenize(hay_title))
        body_tokens = set(tokenize(chunk.content[:4000]))
        score = 0.0
        for qt in query_tokens:
            if qt in title_tokens:
                score += 3.0
            elif any(len(qt) >= 4 and len(t) >= 4 and (t.startswith(qt[:4]) or qt.startswith(t[:4])) for t in title_tokens):
                score += 1.5
            if qt in body_tokens:
                score += 1.0
            elif any(len(qt) >= 4 and len(t) >= 4 and (t.startswith(qt[:4]) or qt.startswith(t[:4])) for t in body_tokens):
                score += 0.5
        if score > 0:
            scored.append((score, chunk))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item[1] for item in scored[:top_k]]


async def retrieve_relevant_notes(
    db: AsyncSession,
    user_id: str,
    query: str,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    query_tokens = set(tokenize(query))
    if not query_tokens:
        return []

    stmt = (
        select(Note)
        .where(
            Note.space_id.is_(None),
            or_(Note.created_by == user_id, Note.user_id == user_id),
        )
        .order_by(desc(Note.recorded_at))
        .limit(80)
    )
    notes = list((await db.execute(stmt)).scalars().all())
    scored: list[tuple[float, Note]] = []
    for n in notes:
        tags_text = " ".join(str(t) for t in (n.tags or []) if t)
        actions_text = " ".join(
            str(a.get("text") or "") for a in (n.action_items or []) if isinstance(a, dict)
        )
        hay = f"{n.title or ''} {tags_text} {n.summary or ''} {actions_text}"
        tokens = set(tokenize(hay))
        overlap = sum(
            1.0
            if qt in tokens
            else (0.5 if any(len(qt) >= 4 and len(t) >= 4 and (t.startswith(qt[:4]) or qt.startswith(t[:4])) for t in tokens) else 0.0)
            for qt in query_tokens
        )
        if overlap > 0:
            scored.append((overlap, n))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    results: list[dict[str, Any]] = []
    for _score, n in scored[:top_k]:
        snippet = (n.summary or "").strip()
        if not snippet and isinstance(n.action_items, list) and n.action_items:
            first_items = [str(a.get("text") or "").strip() for a in n.action_items[:3] if isinstance(a, dict)]
            snippet = "; ".join(i for i in first_items if i)
        results.append(
            {
                "id": str(n.id),
                "title": n.title or "Заметка",
                "tags": list(n.tags or []),
                "snippet": snippet[:240],
                "kind": n.kind,
            }
        )
    return results


def parse_memory_suggestions(raw_text: str) -> tuple[str, list[dict[str, str]]]:
    suggestions: list[dict[str, str]] = []

    def _replace(match: re.Match[str]) -> str:
        raw_json = match.group(1)
        try:
            data = json.loads(raw_json)
            if isinstance(data, dict):
                slug = normalize_memory_slug(str(data.get("slug") or ""))
                title = str(data.get("title") or slug).strip()[:160]
                description = str(data.get("description") or "").strip()[:320]
                content_append = str(data.get("content_append") or data.get("content") or "").strip()
                if content_append:
                    suggestions.append(
                        {
                            "slug": slug,
                            "title": title,
                            "description": description,
                            "content_append": content_append[:2000],
                        }
                    )
        except Exception:
            pass
        return ""

    cleaned = _MEMORY_SUGGESTION_RE.sub(_replace, raw_text).strip()
    return cleaned, suggestions[:2]


def filter_chunks_by_scopes(
    chunks: list[BrainMemoryFile],
    rag_scopes: list[str] | None,
) -> list[BrainMemoryFile]:
    if not rag_scopes:
        return chunks
    cleaned_scopes = [str(s).strip().lower().strip("/") for s in rag_scopes if str(s).strip()]
    if not cleaned_scopes:
        return chunks
    matched: list[BrainMemoryFile] = []
    for ch in chunks:
        slug_low = (ch.slug or "").lower()
        title_low = (ch.title or "").lower()
        if any(
            slug_low == sc
            or slug_low.startswith(f"{sc}/")
            or slug_low.startswith(sc)
            or sc in title_low
            for sc in cleaned_scopes
        ):
            matched.append(ch)
    return matched or chunks


def resolve_pinned_chunks(
    all_chunks: list[BrainMemoryFile],
    pinned_doc_ids: list[str] | None,
) -> list[BrainMemoryFile]:
    if not pinned_doc_ids:
        return []
    wanted = {str(item).strip().lower() for item in pinned_doc_ids if str(item).strip()}
    if not wanted:
        return []
    pinned: list[BrainMemoryFile] = []
    for ch in all_chunks:
        if str(ch.id).lower() in wanted or (ch.slug or "").lower() in wanted:
            pinned.append(ch)
    return pinned


def _format_attached_links_block(attached_links: list[dict[str, Any]] | None) -> str:
    if not attached_links:
        return ""
    blocks: list[str] = []
    for item in attached_links[:5]:
        url = str(item.get("url") or "").strip()
        title = str(item.get("title") or url).strip()
        source = str(item.get("source") or "web").strip()
        markdown = str(item.get("markdown") or "").strip()[:12000]
        if markdown:
            blocks.append(f"### {title}\nURL: {url} (source: {source})\n\n{markdown}")
    if not blocks:
        return ""
    return "[ATTACHED_LINKS_CONTEXT]\n" + "\n\n---\n\n".join(blocks)


def _build_attachment_parts(attachments: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    import base64

    parts: list[dict[str, Any]] = []
    for att in (attachments or [])[:6]:
        filename = str(att.get("filename") or "file").strip()
        mime_type = str(att.get("mime_type") or "application/octet-stream").strip().lower()
        data_bytes = att.get("data_bytes")
        if not isinstance(data_bytes, (bytes, bytearray)) or not data_bytes:
            continue
        if mime_type.startswith(("image/", "audio/")) or mime_type == "application/pdf":
            b64 = base64.b64encode(bytes(data_bytes)).decode("ascii")
            parts.append({"text": f"[Вложение: {filename} ({mime_type})]"})
            parts.append({"inline_data": {"mime_type": mime_type, "data": b64}})
        else:
            decoded = bytes(data_bytes).decode("utf-8", errors="replace").strip()[:16000]
            if decoded:
                parts.append({"text": f"[Вложение-документ: {filename}]\n{decoded}"})
    return parts


async def generate_brain_reply(
    *,
    index_content: str,
    relevant_chunks: list[BrainMemoryFile],
    relevant_notes: list[dict[str, Any]],
    category_name: str,
    category_prompt: str,
    history: list[dict[str, str]],
    user_message: str,
    space_name: str | None = None,
    space_prompt: str | None = None,
    pinned_chunks: list[BrainMemoryFile] | None = None,
    rag_scopes: list[str] | None = None,
    model_override: str | None = None,
    attached_links: list[dict[str, Any]] | None = None,
    attachments: list[dict[str, Any]] | None = None,
) -> tuple[str, list[dict[str, str]], str]:
    """3-layer prompt assembly:
    Layer 1: Global Second Brain (index.md + relevant chunks + notes).
    Layer 2: Local group/space (brain_spaces system_prompt, pinned_doc_ids, rag_scopes, model_override).
    Layer 3: Thread context (history + attached links + media/file attachments).
    """
    system_parts = [
        "Ты — личный AI-ассистент и Second Brain владельца приложения «По полочкам».",
        "У тебя нет ограничений только рамками приложения: помогай с любыми темами — код, проекты, планы, быт, идеи, обучение, тексты.",
        "Отвечай по-русски, структурированно, конкретно и без воды. Можно использовать Markdown.",
    ]
    # Layer 1: Global Second Brain
    if index_content.strip():
        system_parts.append(f"[LAYER_1_GLOBAL_MEMORY_INDEX: index.md]\n{index_content.strip()[:6000]}")
    if relevant_chunks:
        chunk_blocks = [
            f"### {ch.slug} — {ch.title}\n{ch.content.strip()[:3500]}"
            for ch in relevant_chunks
        ]
        system_parts.append("[LAYER_1_RELEVANT_MEMORY_CHUNKS]\n" + "\n\n".join(chunk_blocks))
    if relevant_notes:
        note_lines = [
            f"- {n['title']} [{', '.join(n['tags'])}]: {n['snippet']}"
            for n in relevant_notes
        ]
        system_parts.append("[LAYER_1_RELEVANT_APP_NOTES]\n" + "\n".join(note_lines))

    # Layer 2: Local group / brain_space context
    if category_prompt.strip():
        system_parts.append(
            f"[LAYER_2_CATEGORY_CONTEXT: {category_name}]\n{category_prompt.strip()}"
        )
    if space_name or (space_prompt or "").strip() or pinned_chunks:
        header = f"[LAYER_2_SPACE_CONTEXT: {space_name or 'Пространство'}]"
        if rag_scopes:
            header += f"\nRAG Scopes: {', '.join(rag_scopes)}"
        if (space_prompt or "").strip():
            system_parts.append(f"{header}\n{(space_prompt or '').strip()}")
        else:
            system_parts.append(header)
    if pinned_chunks:
        pinned_blocks = [
            f"### [PINNED] {ch.slug} — {ch.title}\n{ch.content.strip()[:5000]}"
            for ch in pinned_chunks
        ]
        system_parts.append("[LAYER_2_PINNED_DOCS]\n" + "\n\n".join(pinned_blocks))

    system_parts.append(
        "[MEMORY_UPDATE_PROTOCOL]\n"
        "Если пользователь явно сообщил устойчивый факт, решение, предпочтение или важное обновление по проекту, "
        "которое стоит сохранить в долгосрочную память между чатами, добавь В САМЫЙ КОНЕЦ ответа ровно один блок:\n"
        "```memory_suggestion\n"
        '{"slug":"topics/short_name.md","title":"Название файла","description":"Кратко о чём файл","content_append":"- Короткий факт для сохранения"}\n'
        "```\n"
        "Не добавляй этот блок на обычные вопросы без новых устойчивых фактов."
    )

    # Layer 3: Thread context (history + links + attachments + message)
    contents: list[dict[str, Any]] = []
    for msg in history[-16:]:
        role = "model" if msg["role"] == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": msg["content"]}]})

    user_parts: list[dict[str, Any]] = []
    links_block = _format_attached_links_block(attached_links)
    if links_block:
        user_parts.append({"text": links_block})
    user_parts.extend(_build_attachment_parts(attachments))
    user_parts.append({"text": user_message})
    contents.append({"role": "user", "parts": user_parts})

    raw_reply, used_model = await gemini_generate_content_with_meta(
        contents,
        system_prompt="\n\n".join(system_parts),
        max_output_tokens=2048,
        temperature=0.4,
        timeout=60.0,
        per_model_timeout_cap=25.0,
        preferred_model=model_override,
    )
    cleaned_reply, suggestions = parse_memory_suggestions(raw_reply)
    return cleaned_reply or raw_reply, suggestions, used_model


_TRANSCRIPT_TAG_RE = re.compile(
    r"^\s*\[\[TRANSCRIPT:\s*([\s\S]*?)\]\]\s*",
    flags=re.IGNORECASE,
)


def _extract_audio_transcript_prefix(raw_reply: str) -> tuple[str, str]:
    match = _TRANSCRIPT_TAG_RE.match(raw_reply or "")
    if not match:
        return "🎤 Голосовое сообщение", (raw_reply or "").strip()
    transcript = re.sub(r"\s+", " ", match.group(1)).strip()[:1000]
    cleaned = _TRANSCRIPT_TAG_RE.sub("", raw_reply, count=1).strip()
    return (transcript or "🎤 Голосовое сообщение"), (cleaned or (raw_reply or "").strip())


async def generate_brain_audio_reply(
    *,
    audio_bytes: bytes,
    audio_mime_type: str,
    index_content: str,
    category_name: str,
    category_prompt: str,
    history: list[dict[str, str]],
) -> tuple[str, str, list[dict[str, str]], str]:
    """Send raw audio directly to Gemini in one turn and return (transcript, reply, suggestions, model)."""
    import base64

    system_parts = [
        "Ты — личный AI-ассистент и Second Brain владельца приложения «По полочкам».",
        "У тебя нет ограничений только рамками приложения: помогай с любыми темами — код, проекты, планы, быт, идеи, обучение, тексты.",
        "Пользователь прислал голосовое сообщение. Отвечай по-русски, структурированно, конкретно и без воды. Можно использовать Markdown.",
        "В САМОЙ ПЕРВОЙ СТРОКЕ ответа укажи краткую дословную расшифровку вопроса пользователя в формате:\n[[TRANSCRIPT: текст вопроса]]\nПосле этого с новой строки дай сам ответ.",
    ]
    if category_prompt.strip():
        system_parts.append(
            f"[CATEGORY_CONTEXT: {category_name}]\n{category_prompt.strip()}"
        )
    if index_content.strip():
        system_parts.append(f"[MEMORY_INDEX: index.md]\n{index_content.strip()[:6000]}")

    system_parts.append(
        "[MEMORY_UPDATE_PROTOCOL]\n"
        "Если пользователь явно сообщил устойчивый факт, решение, предпочтение или важное обновление по проекту, "
        "которое стоит сохранить в долгосрочную память между чатами, добавь В САМЫЙ КОНЕЦ ответа ровно один блок:\n"
        "```memory_suggestion\n"
        '{"slug":"topics/short_name.md","title":"Название файла","description":"Кратко о чём файл","content_append":"- Короткий факт для сохранения"}\n'
        "```\n"
        "Не добавляй этот блок на обычные вопросы без новых устойчивых фактов."
    )

    contents: list[dict[str, Any]] = []
    for msg in history[-16:]:
        role = "model" if msg["role"] == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": msg["content"]}]})

    b64_audio = base64.b64encode(audio_bytes).decode("ascii")
    contents.append(
        {
            "role": "user",
            "parts": [
                {"text": "Прослушай голосовое сообщение и ответь на него."},
                {"inline_data": {"mime_type": audio_mime_type, "data": b64_audio}},
            ],
        }
    )

    raw_reply, used_model = await gemini_generate_content_with_meta(
        contents,
        system_prompt="\n\n".join(system_parts),
        max_output_tokens=2048,
        temperature=0.4,
        timeout=60.0,
        per_model_timeout_cap=30.0,
    )
    user_transcript, reply_body = _extract_audio_transcript_prefix(raw_reply)
    cleaned_reply, suggestions = parse_memory_suggestions(reply_body)
    return user_transcript, (cleaned_reply or reply_body), suggestions, used_model
