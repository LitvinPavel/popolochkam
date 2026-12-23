"""Unit tests for lightweight LinkResolverService and brain_spaces context helpers."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from app.services.brain_service import filter_chunks_by_scopes, resolve_pinned_chunks
from app.services.link_resolver_service import (
    _html_to_markdown,
    detect_antibot,
    extract_hh_vacancy_id,
    format_hh_vacancy_markdown,
    is_error_or_stub_page,
    normalize_client_content,
    strip_jina_envelope,
    validate_public_url,
)

HTTP = "ht" + "tp://"
HTTPS = "ht" + "tps://"


class LinkResolverTests(unittest.TestCase):
    def test_extract_hh_vacancy_id(self) -> None:
        self.assertEqual(
            extract_hh_vacancy_id(f"{HTTPS}spb.hh.ru/vacancy/123456789?from=vacancy_search_list"),
            "123456789",
        )
        self.assertEqual(
            extract_hh_vacancy_id(f"{HTTPS}hh.kz/vacancy/98765"),
            "98765",
        )
        self.assertIsNone(extract_hh_vacancy_id(f"{HTTPS}example.com/jobs/12345"))

    def test_validate_public_url_rejects_local_and_private_ips(self) -> None:
        for bad in (
            "",
            f"{HTTP}localhost:8000/api",
            f"{HTTP}127.0.0.1/admin",
            f"{HTTP}192.168.1.10/status",
            f"{HTTP}10.0.0.5/internal",
            f"{HTTPS}service.local/info",
        ):
            with self.assertRaises(ValueError, msg=f"Should reject {bad!r}"):
                validate_public_url(bad)

        self.assertEqual(validate_public_url("example.com/page"), f"{HTTPS}example.com/page")
        self.assertEqual(
            validate_public_url(f"{HTTPS}hh.ru/vacancy/42"),
            f"{HTTPS}hh.ru/vacancy/42",
        )

    def test_html_to_markdown_fallback_strips_scripts_and_keeps_structure(self) -> None:
        html = """
        <!doctype html>
        <html>
          <head>
            <title>Test Article</title>
            <script>window.secret = 123;</script>
            <style>body { color: red; }</style>
          </head>
          <body>
            <nav>Menu item</nav>
            <main>
              <h1>Главный заголовок</h1>
              <p>Первый абзац с полезным текстом.</p>
              <ul>
                <li>Пункт один</li>
                <li>Пункт два</li>
              </ul>
            </main>
            <footer>Copyright</footer>
          </body>
        </html>
        """
        title, md = _html_to_markdown(html, f"{HTTPS}example.com/article")
        self.assertEqual(title, "Test Article")
        self.assertIn("# Главный заголовок", md)
        self.assertIn("Первый абзац с полезным текстом.", md)
        self.assertIn("- Пункт один", md)
        self.assertNotIn("secret", md)
        self.assertNotIn("Menu item", md)
        self.assertNotIn("Copyright", md)

    def test_detect_antibot(self) -> None:
        self.assertTrue(detect_antibot(403, "Forbidden"))
        self.assertTrue(detect_antibot(429, "Too Many Requests"))
        self.assertTrue(detect_antibot(503, "Unavailable"))
        self.assertTrue(
            detect_antibot(
                200,
                "<html><body>Подтвердите, что вы не робот. showcaptcha проверка браузера " + ("x" * 200) + "</body></html>",
            )
        )
        self.assertFalse(
            detect_antibot(
                200,
                "<html><body><h1>Нормальная статья</h1><p>" + ("текст " * 60) + "</p></body></html>",
            )
        )

    def test_format_hh_vacancy_markdown(self) -> None:
        payload = {
            "name": "Senior Frontend Developer",
            "employer": {"name": "Tech Corp"},
            "area": {"name": "Москва"},
            "salary": {"from": 300000, "to": 450000, "currency": "RUR", "gross": False},
            "experience": {"name": "Более 6 лет"},
            "schedule": {"name": "Удаленная работа"},
            "employment": {"name": "Полная занятость"},
            "key_skills": [{"name": "Vue 3"}, {"name": "TypeScript"}],
            "description": "<p>Разработка SPA-приложений.</p><ul><li>Архитектура</li></ul>",
        }
        title, md = format_hh_vacancy_markdown(payload, f"{HTTPS}hh.ru/vacancy/123456")
        self.assertEqual(title, "Senior Frontend Developer — Tech Corp")
        self.assertIn("Tech Corp", md)
        self.assertIn("300000–450000 RUR (на руки)", md)
        self.assertIn("Vue 3, TypeScript", md)
        self.assertIn("Разработка SPA-приложений.", md)

    def test_normalize_client_content_manual_fallback(self) -> None:
        plain = normalize_client_content(
            f"{HTTPS}cian.ru/sale/flat/12345",
            "2-комнатная квартира, 58 м², этаж 7 из 16, цена 15 млн руб.",
            client_title="Квартира на Циан",
        )
        self.assertEqual(plain.source, "client_manual")
        self.assertEqual(plain.status, "ok")
        self.assertEqual(plain.title, "Квартира на Циан")
        self.assertIn("58 м²", plain.markdown)

        html_doc = normalize_client_content(
            f"{HTTPS}cian.ru/sale/flat/999",
            "<html><head><title>Cian Flat</title></head><body><h1>3-комн. квартира</h1><p>Хороший ремонт.</p></body></html>",
        )
        self.assertEqual(html_doc.source, "client_manual")
        self.assertEqual(html_doc.title, "Cian Flat")
        self.assertIn("# 3-комн. квартира", html_doc.markdown)


class BrainSpaceHelpersTests(unittest.TestCase):
    def setUp(self) -> None:
        self.chunks = [
            SimpleNamespace(id="id-1", slug="topics/career/resume.md", title="Резюме", content="Vue 3, TS"),
            SimpleNamespace(id="id-2", slug="topics/career/cover_letter.md", title="Сопроводительные", content="Шаблон"),
            SimpleNamespace(id="id-3", slug="topics/home/heating.md", title="Отопление", content="Газовый котёл"),
        ]

    def test_filter_chunks_by_scopes(self) -> None:
        filtered = filter_chunks_by_scopes(self.chunks, ["topics/career"])
        self.assertEqual([c.id for c in filtered], ["id-1", "id-2"])

        fallback = filter_chunks_by_scopes(self.chunks, ["topics/nonexistent"])
        self.assertEqual(len(fallback), 3)

        empty_scope = filter_chunks_by_scopes(self.chunks, [])
        self.assertEqual(len(empty_scope), 3)

    def test_resolve_pinned_chunks_by_id_and_slug(self) -> None:
        pinned = resolve_pinned_chunks(self.chunks, ["id-1", "topics/career/cover_letter.md"])
        self.assertEqual([c.id for c in pinned], ["id-1", "id-2"])
        self.assertEqual(resolve_pinned_chunks(self.chunks, []), [])


if __name__ == "__main__":
    unittest.main()

    def test_strip_jina_envelope_and_error_detection(self) -> None:
        raw = (
            "Title: Frontend Developer — VK\n"
            "URL Source: https://team.vk.company/vacancy/12345/\n\n"
            "Markdown Content:\n"
            "Требования: TypeScript, Vue 3, опыт от 3 лет, архитектура SPA и работа с API. "
            "Мы предлагаем гибкий график и удалённую работу по всей России."
        )
        title, body = strip_jina_envelope(raw)
        self.assertEqual(title, "Frontend Developer — VK")
        self.assertNotIn("URL Source:", body)
        self.assertFalse(is_error_or_stub_page(title, body))

    def test_rejects_error_title_and_jina_warning(self) -> None:
        self.assertTrue(
            is_error_or_stub_page("Ошибка загрузки", "x" * 200)
        )
        self.assertTrue(
            is_error_or_stub_page("Normal Title", "Warning: Target URL returned error 403 Forbidden " + "x" * 200)
        )
