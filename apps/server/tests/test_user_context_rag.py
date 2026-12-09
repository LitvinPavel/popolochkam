"""Unit tests for dynamic user RAG context ranking, isolation, and extraction."""

from pathlib import Path
import sys
import unittest
from uuid import uuid4

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app.models import UserContextItem  # noqa: E402
from app.services.user_context_service import (  # noqa: E402
    _normalize_extracted_items,
    _scope_filter,
    rank_context_items,
)


class UserContextRagTests(unittest.TestCase):
    def test_rank_context_items_prefers_relevant_project_and_person(self):
        items = [
            UserContextItem(
                id=uuid4(),
                user_id="u1",
                category="project",
                title="Проект Альфа",
                summary="Редизайн мобильного приложения и перевод API на FastAPI.",
                keywords=["альфа", "fastapi", "редизайн"],
            ),
            UserContextItem(
                id=uuid4(),
                user_id="u1",
                category="person",
                title="Марина",
                summary="Продакт-менеджер по проекту Альфа.",
                keywords=["марина", "продакт", "альфа"],
            ),
            UserContextItem(
                id=uuid4(),
                user_id="u1",
                category="topic",
                title="Дача и ремонт",
                summary="Покупка стройматериалов и уход за садом на выходных.",
                keywords=["дача", "ремонт", "сад"],
            ),
        ]

        ranked = rank_context_items("Созвониться с Мариной по проекту Альфа", items, top_k=2)
        self.assertEqual(len(ranked), 2)
        titles = {item.title for item in ranked}
        self.assertEqual(titles, {"Проект Альфа", "Марина"})

    def test_scope_filter_isolates_user_and_shared_space(self):
        space_id = uuid4()
        personal_clause = str(_scope_filter("user-1", None).compile())
        space_clause = str(_scope_filter("user-1", space_id).compile())

        self.assertIn("user_context_items.space_id IS NULL", personal_clause)
        self.assertIn("user_context_items.user_id", personal_clause)
        self.assertIn("user_context_items.space_id =", space_clause)
        self.assertNotIn("user_context_items.user_id", space_clause)

    def test_normalize_extracted_items_deduplicates_and_sanitizes(self):
        raw = {
            "items": [
                {
                    "category": "project",
                    "title": "  По полочкам ",
                    "summary": "Личный трекер заметок и задач.",
                    "keywords": ["#заметки", "Задачи", "задачи"],
                },
                {
                    "category": "project",
                    "title": "по   полочкам",
                    "summary": "Дубль должен быть отфильтрован.",
                    "keywords": ["дубль"],
                },
                {
                    "category": "unknown_cat",
                    "title": "Иван",
                    "summary": "Дизайнер команды.",
                    "keywords": ["дизайн"],
                },
            ]
        }
        cleaned = _normalize_extracted_items(raw)
        self.assertEqual(len(cleaned), 2)
        self.assertEqual(cleaned[0]["keywords"], ["заметки", "задачи"])
        self.assertEqual(cleaned[1]["category"], "topic")


if __name__ == "__main__":
    unittest.main()
