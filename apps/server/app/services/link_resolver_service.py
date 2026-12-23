"""Lightweight link resolver service without headless browsers.

Cascade:
1. Official API (hh.ru vacancy endpoint).
2. Lightweight HTTP fetch (httpx) + text extractor (trafilatura if available, else HTMLParser fallback).
3. External API reader fallback (configurable via EXTERNAL_READER_URL, e.g. Jina Reader).
4. Client/manual fallback for strict anti-bot sites (e.g. Cian).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
import ipaddress
import logging
import os
import re
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

MAX_CONTENT_CHARS = 18_000
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024  # 2 MB cap to protect minimal VPS RAM
DEFAULT_EXTERNAL_READER_URL = "https://r.jina.ai/"

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
}

_HH_VACANCY_RE = re.compile(
    r"https?://(?:[a-z0-9-]+\.)?hh\.(?:ru|kz|by|uz)/vacancy/(\d+)",
    flags=re.IGNORECASE,
)

_ANTIBOT_MARKERS = (
    "showcaptcha",
    "captcha",
    "ddos-guard",
    "cf-challenge",
    "just a moment",
    "attention required! | cloudflare",
    "checking your browser",
    "enable javascript and cookies",
    "подтвердите, что вы не робот",
    "проверка браузера",
    "включите javascript",
    "вы не робот",
    "access denied",
)

_ERROR_TITLE_MARKERS = (
    "ошибка загрузки",
    "ошибка 403",
    "ошибка 404",
    "доступ запрещён",
    "доступ запрещен",
    "страница не найдена",
    "не удалось загрузить",
    "just a moment",
    "attention required",
    "cloudflare",
    "access denied",
    "403 forbidden",
    "404 not found",
    "ddos-guard",
    "проверка браузера",
    "robot or human",
)

_JINA_ERROR_MARKERS = (
    "warning: target url returned error",
    "warning: this page maybe not yet fully loaded",
    '"error":"',
    "err_blocked",
)


def strip_jina_envelope(raw_text: str) -> tuple[str, str]:
    """Extract Title and clean body after 'Markdown Content:' from Jina Reader output."""
    text = (raw_text or "").strip()
    title = ""
    title_match = re.search(r"^Title:\s*(.+)$", text, flags=re.MULTILINE)
    if title_match:
        title = title_match.group(1).strip()[:240]
    marker = "Markdown Content:"
    if marker in text:
        body = text.split(marker, 1)[1].strip()
    else:
        body_lines = []
        for line in text.splitlines():
            if re.match(r"^(?:Title|URL Source|Published Time|Warning):\s*", line):
                continue
            body_lines.append(line)
        body = "\n".join(body_lines).strip()
    return title, body


def is_error_or_stub_page(title: str, markdown: str) -> bool:
    t_low = (title or "").lower().strip()
    m_low = (markdown or "").lower()[:2000]
    if any(marker in t_low for marker in _ERROR_TITLE_MARKERS):
        return True
    if any(marker in m_low for marker in _JINA_ERROR_MARKERS):
        return True
    if len((markdown or "").strip()) < 100:
        return True
    return False


@dataclass
class ResolvedLink:
    url: str
    title: str
    markdown: str
    source: str  # 'hh_api' | 'httpx_extractor' | 'external_reader' | 'client_manual'
    status: str  # 'ok' | 'needs_manual' | 'error'
    error: str | None = None
    char_count: int = 0
    fetched_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _truncate_markdown(text: str, max_chars: int = MAX_CONTENT_CHARS) -> str:
    cleaned = re.sub(r"\n{3,}", "\n\n", (text or "").strip())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[:max_chars].rstrip() + "\n\n… [содержимое обрезано по лимиту]"


def validate_public_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if not url:
        raise ValueError("URL не может быть пустым")
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Некорректный URL")
    host = parsed.hostname.lower().strip("[]")
    if host in {"localhost", "0.0.0.0"} or host.endswith(".local"):
        raise ValueError("Локальные адреса запрещены")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError("Приватные IP-адреса запрещены")
    except ValueError as exc:
        if "запрещены" in str(exc):
            raise
        # hostname is a domain name, not an IP literal
    return url


def extract_hh_vacancy_id(url: str) -> str | None:
    match = _HH_VACANCY_RE.search(url or "")
    return match.group(1) if match else None


def is_html_content(text: str) -> bool:
    sample = (text or "")[:1000].lower()
    return any(tag in sample for tag in ("<html", "<body", "<div", "<p", "<h1", "<h2", "<article", "<!doctype"))


def detect_antibot(status_code: int, text: str) -> bool:
    if status_code in {403, 429, 503}:
        return True
    sample = (text or "")[:12_000].lower()
    if len(sample) < 120:
        return False
    hits = sum(1 for marker in _ANTIBOT_MARKERS if marker in sample)
    # Single strong marker + very short body usually means challenge page
    if hits >= 2:
        return True
    if hits == 1 and len((text or "").strip()) < 15_000:
        if any(strong in sample for strong in ("showcaptcha", "cf-challenge", "ddos-guard", "подтвердите, что вы не робот")):
            return True
    return False


class _SimpleMarkdownHTMLParser(HTMLParser):
    _SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "iframe", "template"}
    _BLOCK_TAGS = {"p", "div", "section", "article", "main", "header", "br", "tr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self._heading_level = 0
        self.title_parts: list[str] = []
        self.out: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t == "title":
            self._in_title = True
        elif t in {"h1", "h2", "h3", "h4"}:
            self._heading_level = int(t[1])
            self.out.append("\n\n" + ("#" * self._heading_level) + " ")
        elif t == "li":
            self.out.append("\n- ")
        elif t in self._BLOCK_TAGS:
            self.out.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t == "title":
            self._in_title = False
        elif t in {"h1", "h2", "h3", "h4"}:
            self._heading_level = 0
            self.out.append("\n\n")
        elif t in {"p", "section", "article", "main", "ul", "ol"}:
            self.out.append("\n\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        text = unescape(data)
        if self._in_title:
            self.title_parts.append(text)
            return
        compact = re.sub(r"[ \t\r\f\v]+", " ", text)
        if compact.strip():
            self.out.append(compact)

    def get_result(self) -> tuple[str, str]:
        title = re.sub(r"\s+", " ", "".join(self.title_parts)).strip()[:240]
        raw = "".join(self.out)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        cleaned_lines = [line for line in lines if line]
        markdown = "\n\n".join(cleaned_lines)
        return title, _truncate_markdown(markdown)


def _html_to_markdown(html: str, url: str) -> tuple[str, str]:
    # Optional trafilatura fast path if installed on VPS
    try:
        import trafilatura  # type: ignore

        extracted = trafilatura.extract(
            html,
            url=url,
            output_format="markdown",
            include_links=False,
            include_tables=True,
        )
        if extracted and len(extracted.strip()) >= 80:
            title_match = re.search(r"<title[^>]*>([\s\S]*?)</title>", html, flags=re.IGNORECASE)
            title = re.sub(r"\s+", " ", unescape(title_match.group(1))).strip()[:240] if title_match else ""
            return title, _truncate_markdown(extracted)
    except Exception:
        pass

    parser = _SimpleMarkdownHTMLParser()
    parser.feed(html)
    parser.close()
    return parser.get_result()


def format_hh_vacancy_markdown(data: dict[str, Any], url: str) -> tuple[str, str]:
    name = str(data.get("name") or "Вакансия HH").strip()
    employer = data.get("employer") or {}
    employer_name = str(employer.get("name") or "").strip() if isinstance(employer, dict) else ""
    area = data.get("area") or {}
    area_name = str(area.get("name") or "").strip() if isinstance(area, dict) else ""

    salary = data.get("salary")
    salary_str = "не указана"
    if isinstance(salary, dict):
        s_from = salary.get("from")
        s_to = salary.get("to")
        curr = salary.get("currency") or ""
        gross = " (до вычета налогов)" if salary.get("gross") is True else (" (на руки)" if salary.get("gross") is False else "")
        if s_from and s_to:
            salary_str = f"{s_from}–{s_to} {curr}{gross}"
        elif s_from:
            salary_str = f"от {s_from} {curr}{gross}"
        elif s_to:
            salary_str = f"до {s_to} {curr}{gross}"

    experience = (data.get("experience") or {}).get("name") or ""
    schedule = (data.get("schedule") or {}).get("name") or ""
    employment = (data.get("employment") or {}).get("name") or ""
    work_format = ", ".join(
        str(item.get("name")) for item in (data.get("work_format") or []) if isinstance(item, dict) and item.get("name")
    )
    key_skills = [
        str(s.get("name")).strip()
        for s in (data.get("key_skills") or [])
        if isinstance(s, dict) and s.get("name")
    ]
    raw_desc = str(data.get("description") or "")
    _, desc_md = _html_to_markdown(raw_desc, url) if raw_desc else ("", "")

    lines = [f"# {name}"]
    if employer_name:
        lines.append(f"**Компания:** {employer_name}")
    if area_name:
        lines.append(f"**Локация:** {area_name}")
    lines.append(f"**Зарплата:** {salary_str}")
    if experience:
        lines.append(f"**Опыт:** {experience}")
    if schedule or employment:
        lines.append(f"**График / занятость:** {', '.join(x for x in (schedule, employment) if x)}")
    if work_format:
        lines.append(f"**Формат работы:** {work_format}")
    if key_skills:
        lines.append(f"**Ключевые навыки:** {', '.join(key_skills)}")
    lines.append(f"**Источник:** {url}")
    if desc_md:
        lines.append("\n## Описание\n\n" + desc_md)

    title = f"{name} — {employer_name}" if employer_name else name
    return title[:240], _truncate_markdown("\n".join(lines))


def normalize_client_content(url: str, raw_content: str, client_title: str | None = None) -> ResolvedLink:
    """Accept text or extracted HTML/DOM from client (e.g. Cian anti-bot manual fallback)."""
    safe_url = validate_public_url(url)
    text = (raw_content or "").strip()
    if not text:
        raise ValueError("Переданный текст пуст")
    if is_html_content(text):
        parsed_title, markdown = _html_to_markdown(text, safe_url)
    else:
        parsed_title = ""
        markdown = _truncate_markdown(text)
    title = (client_title or "").strip()[:240] or parsed_title or urlparse(safe_url).hostname or safe_url
    return ResolvedLink(
        url=safe_url,
        title=title,
        markdown=markdown,
        source="client_manual",
        status="ok",
        error=None,
        char_count=len(markdown),
        fetched_at=_now_iso(),
    )


class LinkResolverService:
    """Lightweight server-side resolver using a 3-stage cascade without Chromium."""

    def __init__(self, external_reader_url: str | None = None, external_reader_api_key: str | None = None) -> None:
        self.external_reader_url = (
            external_reader_url
            if external_reader_url is not None
            else os.getenv("EXTERNAL_READER_URL", DEFAULT_EXTERNAL_READER_URL)
        ).strip()
        self.external_reader_api_key = (
            external_reader_api_key
            if external_reader_api_key is not None
            else os.getenv("EXTERNAL_READER_API_KEY", "")
        ).strip()

    async def resolve(
        self,
        raw_url: str,
        *,
        client_content: str | None = None,
        client_title: str | None = None,
    ) -> ResolvedLink:
        if client_content and client_content.strip():
            return normalize_client_content(raw_url, client_content, client_title=client_title)

        url = validate_public_url(raw_url)
        fetched_at = _now_iso()

        # Stage 1: Official HH.ru API (+ mobile HTML fallback)
        hh_id = extract_hh_vacancy_id(url)
        if hh_id:
            hh_result = await self._fetch_hh_api(hh_id, url, fetched_at)
            if hh_result is not None:
                return hh_result
            try:
                mobile_url = f"https://m.hh.ru/vacancy/{hh_id}"
                mobile_res, _ = await self._fetch_httpx(mobile_url, fetched_at)
                if mobile_res is not None:
                    mobile_res.url = url
                    mobile_res.source = "httpx_extractor"
                    return mobile_res
            except Exception as exc:
                logger.info("HH mobile fallback failed for %s: %s", hh_id, exc)

        # Stage 2: Lightweight httpx + extractor
        httpx_antibot = False
        httpx_err: str | None = None
        try:
            stage2, httpx_antibot = await self._fetch_httpx(url, fetched_at)
            if stage2 is not None:
                return stage2
        except Exception as exc:
            httpx_err = str(exc)
            logger.info("LinkResolver stage 2 failed for %s: %s", url, exc)

        # Stage 3: External reader API fallback (e.g. Jina Reader)
        if self.external_reader_url:
            try:
                stage3 = await self._fetch_external_reader(url, fetched_at)
                if stage3 is not None:
                    return stage3
            except Exception as exc:
                logger.info("LinkResolver stage 3 failed for %s: %s", url, exc)

        host = urlparse(url).hostname or url
        reason = (
            f"Сайт ({host}) защищён от автоматического чтения (антибот/капча). Вставьте текст страницы вручную."
            if httpx_antibot
            else (
                f"Не удалось автоматически прочитать страницу ({host}): {httpx_err or 'пустой ответ'}. "
                "Вставьте текст страницы вручную или попробуйте позже."
            )
        )
        return ResolvedLink(
            url=url,
            title=host,
            markdown="",
            source="httpx_extractor",
            status="needs_manual",
            error=reason,
            char_count=0,
            fetched_at=fetched_at,
        )

    async def _fetch_hh_api(self, vacancy_id: str, url: str, fetched_at: str) -> ResolvedLink | None:
        api_url = f"https://api.hh.ru/vacancies/{vacancy_id}"
        headers = {
            "HH-User-Agent": "PoPoLochkam-Brain/1.0 (https://github.com/LitvinPavel/popolochkam)",
            "User-Agent": "PoPoLochkam-Brain/1.0 (+https://github.com/LitvinPavel/popolochkam)",
            "Accept": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
                resp = await client.get(api_url, headers=headers)
            if resp.status_code != 200:
                logger.info("HH API returned %s for vacancy %s", resp.status_code, vacancy_id)
                return None
            data = resp.json()
            title, markdown = format_hh_vacancy_markdown(data, url)
            return ResolvedLink(
                url=url,
                title=title,
                markdown=markdown,
                source="hh_api",
                status="ok",
                error=None,
                char_count=len(markdown),
                fetched_at=fetched_at,
            )
        except Exception as exc:
            logger.warning("HH API error for %s: %s", vacancy_id, exc)
            return None

    async def _fetch_httpx(self, url: str, fetched_at: str) -> tuple[ResolvedLink | None, bool]:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
            resp = await client.get(url, headers=_BROWSER_HEADERS)
        raw_bytes = resp.content[:MAX_DOWNLOAD_BYTES]
        text = raw_bytes.decode(resp.encoding or "utf-8", errors="replace")
        if detect_antibot(resp.status_code, text):
            return None, True
        if resp.status_code >= 400:
            return None, False

        content_type = (resp.headers.get("content-type") or "").lower()
        if "text/plain" in content_type or "text/markdown" in content_type:
            markdown = _truncate_markdown(text)
            title = urlparse(url).hostname or url
        else:
            title, markdown = _html_to_markdown(text, url)
            title = title or urlparse(url).hostname or url

        if is_error_or_stub_page(title, markdown):
            return None, False

        return (
            ResolvedLink(
                url=url,
                title=title,
                markdown=markdown,
                source="httpx_extractor",
                status="ok",
                error=None,
                char_count=len(markdown),
                fetched_at=fetched_at,
            ),
            False,
        )

    async def _fetch_external_reader(self, url: str, fetched_at: str) -> ResolvedLink | None:
        base = self.external_reader_url
        if "{url}" in base:
            target = base.replace("{url}", url)
        else:
            target = base.rstrip("/") + "/" + url
        headers = {"Accept": "text/markdown, text/plain;q=0.9, */*;q=0.8"}
        if self.external_reader_api_key:
            headers["Authorization"] = f"Bearer {self.external_reader_api_key}"
        async with httpx.AsyncClient(timeout=16.0, follow_redirects=True) as client:
            resp = await client.get(target, headers=headers)
        raw_bytes = resp.content[:MAX_DOWNLOAD_BYTES]
        text = raw_bytes.decode("utf-8", errors="replace").strip()
        if resp.status_code >= 400 or detect_antibot(resp.status_code, text):
            return None
        if len(text) < 80:
            return None
        if "warning: target url returned error" in text.lower()[:400]:
            return None

        title, body = strip_jina_envelope(text)
        markdown = _truncate_markdown(body)
        if is_error_or_stub_page(title, markdown) or detect_antibot(resp.status_code, markdown):
            return None
        return ResolvedLink(
            url=url,
            title=title or urlparse(url).hostname or url,
            markdown=markdown,
            source="external_reader",
            status="ok",
            error=None,
            char_count=len(markdown),
            fetched_at=fetched_at,
        )
