#!/usr/bin/env python3
"""Build lightweight JSON search index for the PoPoLochkam RAG knowledge base.

Usage:
    python3 scripts/build_rag_index.py
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re

ROOT_DIR = Path(__file__).resolve().parents[1]
DOCS_DIR = ROOT_DIR / "docs" / "rag"
OUTPUT_PATH = ROOT_DIR / "apps" / "server" / "app" / "data" / "rag_index.json"

MAX_CHUNK_CHARS = 750

STOP_WORDS = {
    "и", "в", "во", "не", "что", "он", "на", "я", "с", "со", "как", "а", "то",
    "все", "она", "так", "его", "но", "да", "ты", "к", "у", "же", "вы", "за",
    "бы", "по", "только", "ее", "мне", "было", "вот", "от", "меня", "еще",
    "нет", "о", "из", "ему", "теперь", "когда", "даже", "ну", "вдруг", "ли",
    "если", "уже", "или", "ни", "быть", "был", "него", "до", "вас", "нибудь",
    "для", "при", "про", "без", "под", "над", "это", "этот", "эта", "эти",
    "the", "and", "for", "with", "that", "this", "from", "are", "was",
}


def normalize_token(token: str) -> str:
    t = token.lower().replace("ё", "е").strip()
    if len(t) <= 2 or t in STOP_WORDS:
        return ""
    # Lightweight suffix trimming for Russian & English inflection matching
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
    result: list[str] = []
    for item in raw:
        norm = normalize_token(item)
        if norm:
            result.append(norm)
    return result


def split_markdown_sections(content: str, fallback_title: str) -> list[tuple[str, str]]:
    """Split markdown into (section_title, body_text) pairs by ## / ### headings."""
    lines = content.splitlines()
    doc_title = fallback_title
    sections: list[tuple[str, list[str]]] = []
    current_section = fallback_title
    buffer: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("# ") and not stripped.startswith("## "):
            doc_title = stripped[2:].strip() or doc_title
            if not sections and not buffer:
                current_section = doc_title
            continue
        if stripped.startswith("## ") or stripped.startswith("### "):
            body = "\n".join(buffer).strip()
            if body:
                sections.append((current_section, [body]))
            current_section = re.sub(r"^#{2,3}\s+", "", stripped).strip()
            buffer = []
            continue
        buffer.append(line)

    tail = "\n".join(buffer).strip()
    if tail:
        sections.append((current_section, [tail]))

    cleaned: list[tuple[str, str]] = []
    for sec_title, parts in sections:
        text = "\n".join(parts).strip()
        text = re.sub(r"\n{3,}", "\n\n", text)
        if text:
            cleaned.append((f"{doc_title} — {sec_title}" if sec_title != doc_title else doc_title, text))
    return cleaned


def chunk_section(section_title: str, body: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    if len(body) <= max_chars:
        return [body]
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if not current:
            current = para
        elif len(current) + 2 + len(para) <= max_chars:
            current = f"{current}\n\n{para}"
        else:
            chunks.append(current)
            current = para
    if current:
        chunks.append(current)
    return chunks


def build_index() -> dict:
    if not DOCS_DIR.is_dir():
        raise FileNotFoundError(f"RAG docs directory not found: {DOCS_DIR}")

    chunks: list[dict] = []
    doc_files = sorted(DOCS_DIR.glob("*.md"))

    for file_path in doc_files:
        raw_text = file_path.read_text(encoding="utf-8")
        # Extract top-level # title if present
        title_match = re.search(r"^#\s+(.+)$", raw_text, flags=re.MULTILINE)
        doc_title = title_match.group(1).strip() if title_match else file_path.stem

        sections = split_markdown_sections(raw_text, doc_title)
        for sec_idx, (full_section_title, sec_body) in enumerate(sections):
            for sub_idx, chunk_text in enumerate(chunk_section(full_section_title, sec_body)):
                chunk_id = f"{file_path.stem}-{sec_idx + 1}-{sub_idx + 1}"
                tokens = tokenize(f"{full_section_title}\n{chunk_text}")
                chunks.append(
                    {
                        "id": chunk_id,
                        "source": file_path.name,
                        "title": doc_title,
                        "section": full_section_title,
                        "text": chunk_text,
                        "tokens": tokens,
                    }
                )

    return {
        "version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "doc_count": len(doc_files),
        "chunk_count": len(chunks),
        "chunks": chunks,
    }


def main() -> None:
    index = build_index()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(index, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"Built RAG index: {index['doc_count']} docs -> {index['chunk_count']} chunks at {OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
