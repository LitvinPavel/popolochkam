# По полочкам (`popolochkam`) — Прогресс реализации

Актуальный список задач ведётся в [GitHub Issues](https://github.com/LitvinPavel/popolochkam/issues). Архитектура описана в [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md).

**Текущая стадия:** EPIC-1 (Офлайн-ядро PWA и очередь синхронизации) завершён ✅ → Следующий шаг: доводка бэкенда (EPIC-3) и мобильный ввод (EPIC-2)  
**Последнее обновление:** 2026-11-30

---

## Статус по эпикам

| Эпик | Статус | Что реализовано |
| :--- | :--- | :--- |
| **EPIC-1: Офлайн-ядро PWA и очередь синхронизации** | ✅ Готово | `ApiSyncTransport`, polling активных статусов, мерж при `init()`, `visibilitychange` retry + jitter, ручное редактирование и переобработка с тегами в `NoteDetailPanel`, `vercel.json`, `docs/ARCHITECTURE.md`, удаление `PLAN.md` |
| **EPIC-2: Мобильный голосовой ввод и Apple Shortcuts** | ⚪ В работе | Web SpeechRecognition + fallback диктовки, шаблон Apple Shortcuts, Capacitor (v2) |
| **EPIC-3: Тонкий бэкенд FastAPI + GigaChatService** | 🟡 База готова | FastAPI + PostgreSQL 16 + Alembic + Docker Compose + `pytest` + `PATCH` title/summary + `reprocess` с тегами; осталось довести `main.py` и подключить `STTService` / `GigaChatService` |
| **EPIC-4: Локальный STT и масштабирование (v2 на VPS)** | ⚪ Бэклог | `GigaAM` ONNX + Silero VAD + `ffmpeg`, Production Docker Compose, CI |
