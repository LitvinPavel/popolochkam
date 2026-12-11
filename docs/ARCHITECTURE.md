# Архитектура «По полочкам» (`popolochkam`)

## 1. Обзор и продакшн-архитектура

Приложение построено по принципу **Offline-First** и работает из России без VPN:

```text
[PWA на GitHub Pages (pvlitvin.ru)]
        │
        ├── Локально сразу: [IndexedDB (WebStorageAdapter)] ──▶ [UI]
        │
        │  SyncQueueService (online / visibilitychange / backoff + jitter)
        ▼
[FastAPI на Layero (popolochkam-main.layero.app)]
        │
        ├── Auth (/api/auth/*): users (scrypt) + HS256 JWT (2h TTL, token_version)
        ├── Шаг 1 — STT (/api/v1/notes/audio, /transcribe): Yandex SpeechKit v1
        ├── Шаг 2 — LLM (/api/v1/notes/{id}/structure, /text): Sber GigaChat-3-Ultra
        ├── Знания и RAG: BM25 + стемминг (/search, /ask, /related, /digest)
        ├── Интеграции: Telegram-бот (/api/integrations/telegram/webhook), Apple Shortcuts
        └── Хранение: PostgreSQL (Neon / Supabase Pooler) через asyncpg
```

---

## 2. Клиент (`apps/client`)

- **Стек:** Vue 3 (Composition API, `<script setup>`), TypeScript, Pinia, Vue Router, `vite-plugin-pwa` (`registerType: 'prompt'`).
- **Обновление PWA:** `usePwaUpdate.ts` использует нативный `navigator.serviceWorker`, показывает баннер при выходе новой версии и сбрасывает Cache Storage (не затрагивая `IndexedDB`).
- **Надёжная мобильная запись (`RecorderService.ts` + `useRecorder.ts`):**
  - Приоритет `audio/ogg;codecs=opus` (прямая совместимость с Yandex SpeechKit) с фолбэком на `audio/webm` / `audio/mp4`.
  - Периодический `requestData()` с буферизацией чанков, `navigator.wakeLock` (поддержка активного экрана при диктовке) и автопауза при сворачивании вкладки (`visibilitychange`).
- **Offline-First очередь и жизненный цикл (`SyncQueueService.ts` + `notesStore.ts`):**
  - Записи и мутации чекбоксов (`toggle_action`, `add_action`) сохраняются в `IndexedDB` и применяются поверх серверного кэша до завершения синхронизации (конфликт-оверлей без потери локальных галочек).
  - Прозрачный 5-ступенчатый прогресс: `Записано → Ожидает отправки → Распознаётся → Структурируется → Готово` (с сохранением локального аудио и расшифровки при сбое и ручным перезапуском в `NoteDetailPanel.vue`).
- **Двухшаговый пайплайн обработки:**
  1. Аудио отправляется на `POST /api/v1/notes/audio` (`auto_structure=false`) — сервер расшифровывает его через Yandex SpeechKit v1 и возвращает `status: "transcribed"` с `raw_transcript`.
  2. Клиент сразу вызывает `POST /api/v1/notes/{id}/structure` (`GigaChat-3-Ultra`), который формирует `title`, `summary`, `action_items`, `ai_questions`, `tags`, `due_at` и при явном запросе объединяет заметку с существующей (`target_note_id`).
  3. `dedupeNotes()` в `notesStore.ts` исключает дубли при автослиянии.
- **Умная работа с базой знаний (`InboxView.vue`, `NoteDetailPanel.vue`):**
  - Гибридный семантический поиск (мгновенный локальный фильтр + BM25-ранжирование через `/api/v1/notes/search`).
  - Режим диалога **«Спросить у заметок»** (`/api/v1/notes/ask`) с ответом GigaChat по найденным заметкам и кликабельными ссылками-источниками.
  - Блок **«Хронология темы»** (`/api/v1/notes/{id}/related`) внутри карточки — связанные по тегам и смыслу заметки в хронологическом порядке.
  - Панель **«Обзор недели»** (`/api/v1/notes/digest`) за 7/14/30 дней: статистика, частые темы, незавершённые задачи и рекомендации.

---

## 3. Бэкенд (`apps/server`)

- **Стек:** FastAPI, SQLAlchemy 2.0 (async) + `asyncpg`, PostgreSQL, Pydantic v2, `httpx`, `imageio-ffmpeg`.
- **Автоинициализация схемы БД:** `ensure_schema_initialized()` в `deps.py` гарантирует создание таблиц (`users`, `notes`, `spaces`, `space_members`, `space_invites`, `note_activity`, `user_profiles`, `user_context_items`) и индексов/колонок при старте.
- **Безопасность и ограничения (`auth_proxy.py`, `auth.py`, `rate_limit.py`):**
  - Локальная регистрация и вход с хешированием `scrypt`, HS256 JWT с TTL 2 часа и механизмом мгновенного отзыва всех токенов через `users.token_version` (`POST /api/auth/logout`).
  - Полное удаление аккаунта и данных пользователя (`DELETE /api/auth/account`).
  - `SlidingWindowRateLimiter`: 15 req/min на auth-эндпоинты и 30 req/min на AI-операции; лимит размера загружаемого аудио — 25 МБ.
- **AI-надёжность и RAG (`ai_pipeline.py`, `rag_service.py`, `user_context_service.py`, `knowledge_service.py`):**
  - Строгая Pydantic-валидация JSON-ответа от `GigaChat-3-Ultra` с 1 повторной попыткой и безопасным фолбэком, плюс guardrail для неточных дат (`ai_questions`).
  - Персональная память пользователя (`user_context_items`) и пользовательские инструкции (`user_profiles`), подбираемые через BM25 + стемминг без внешних векторных БД.
- **Общие пространства (`spaces.py`, `spaces_service.py`):**
  - Совместные пространства для семьи/команды, приглашения по одноразовым токенам, AI-подсказки для авто-маршрутизации и лента активности (`note_activity`).
- **Внешние каналы и экспорт (`integrations.py`, `notes.py`, `profile.py`):**
  - **Telegram-бот:** привязка аккаунта через `/start <token>` и приём текстовых/голосовых сообщений через `POST /api/integrations/telegram/webhook`.
  - **Apple Shortcuts:** подробная инструкция в `docs/APPLE_SHORTCUTS.md` для iPhone и Apple Watch.
  - **Экспорт:** выгрузка в Markdown/Obsidian (`GET /api/v1/notes/export/markdown?format=zip|single`) и единый календарь задач (`GET /api/v1/notes/export/calendar.ics`).

---

## 4. Архитектурные компромиссы и ограничения

1. **Синхронная AI-обработка (`AI_SYNC_PROCESS=true`):** на serverless-платформах и single-instance Layero распознавание и структурирование выполняются прямо в HTTP-запросе (вместо отдельного воркера), что упрощает деплой, но требует 35–60s таймаутов на клиенте.
2. **BM25 + стемминг вместо векторных эмбеддингов:** поиск по базе знаний и пользовательскому контексту работает на лёгком BM25 с русским/английским стеммингом без `pgvector` и лишней нагрузки на память, что обеспечивает нулевую стоимость инфраструктуры, но не ловит чистые синонимы без общих основ слов.
3. **Короткий TTL токена (2 часа) и Apple Shortcuts:** ради безопасности access-токен живёт 2 часа, поэтому в сценарии Apple Shortcuts используется предварительный запрос `POST /api/auth/login` перед отправкой заметки.
