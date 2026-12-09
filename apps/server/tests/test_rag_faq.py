"""Unit tests for lightweight RAG index retrieval, rate limiting, and FAQ answering."""

import asyncio
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, patch

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app.services.rag_service import (  # noqa: E402
    SlidingWindowRateLimiter,
    answer_faq_question,
    load_rag_index,
    retrieve_chunks,
)


class RagFaqTests(unittest.TestCase):
    def test_index_loads_and_retrieves_offline_info(self):
        index = load_rag_index(force_reload=True)
        self.assertGreater(len(index.get("chunks") or []), 5)

        chunks = retrieve_chunks("Как работает офлайн режим и синхронизация?", top_k=3)
        self.assertTrue(chunks)
        joined = " ".join(c["text"] for c in chunks).lower()
        self.assertIn("интернет", joined)

    def test_retrieves_shared_spaces_info(self):
        chunks = retrieve_chunks("Как пригласить семью в общее пространство?", top_k=3)
        self.assertTrue(chunks)
        joined = " ".join(c["text"] for c in chunks).lower()
        self.assertIn("приглашен", joined)

    def test_rate_limiter_blocks_after_limit(self):
        limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=60)
        self.assertTrue(limiter.allow("1.2.3.4", now=100.0))
        self.assertTrue(limiter.allow("1.2.3.4", now=101.0))
        self.assertTrue(limiter.allow("1.2.3.4", now=102.0))
        self.assertFalse(limiter.allow("1.2.3.4", now=103.0))
        # Different IP still allowed
        self.assertTrue(limiter.allow("5.6.7.8", now=103.0))
        # Window expired
        self.assertTrue(limiter.allow("1.2.3.4", now=161.0))

    def test_answer_faq_uses_gigachat_when_available(self):
        async def _run():
            with patch(
                "app.services.rag_service.call_gigachat_text",
                new=AsyncMock(return_value="Заметки сохраняются в IndexedDB и уходят при появлении сети."),
            ):
                res = await answer_faq_question("Как работает офлайн?")
                self.assertEqual(res["mode"], "gigachat")
                self.assertIn("IndexedDB", res["answer"])
                self.assertTrue(res["sources"])

        asyncio.run(_run())

    def test_answer_faq_validation(self):
        async def _run():
            with self.assertRaises(ValueError):
                await answer_faq_question("а")

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
