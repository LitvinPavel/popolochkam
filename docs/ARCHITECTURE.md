# Архитектура «По полочкам» (`popolochkam`)

## 1. Обзор и текущая продакшн-архитектура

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
        ├── Auth (/api/auth/*): таблица users (scrypt) + HS256 JWT
        ├── Шаг 1 — STT (/api/v1/notes/audio, /transcribe): Yandex SpeechKit v1
        ├── Шаг 2 — LLM (/api/v1/notes/{id}/structure, /text): Sber GigaChat-3-Ultra
        └── Хранение: PostgreSQL (Neon / Supabase Pooler) через asyncpg
```

---

## 2. Клиент (`apps/client`)

- **Стек:** Vue 3 (Composition API, `<script setup>`), TypeScript, Pinia, Vue Router, `vite-plugin-pwa` (`registerType: 'prompt'`).
- **Обновление PWA:** `usePwaUpdate.ts` использует нативный `navigator.serviceWorker`, показывает баннер при выходе новой версии и сбрасывает Cache Storage (не затрагивая `IndexedDB`).
- **Единая точка записи в очередь:** `useRecorder.ts` (приоритет `audio/ogg;codecs=opus` для прямой совместимости со SpeechKit) возвращает `RecordedAudio`; сохранение в `IndexedDB` и постановку в очередь выполняют `notesStore.addVoiceNote` / `addTextNote`.
- **Двухшаговый пайплайн обработки:**
  1. После остановки записи аудио отправляется на `POST /api/v1/notes/audio` (`auto_structure=false`) — сервер расшифровывает его через Yandex SpeechKit и возвращает `status: "transcribed"` с `raw_transcript`.
  2. Сразу после получения расшифровки клиент вызывает `POST /api/v1/notes/{id}/structure` (`GigaChat-3-Ultra`), который формирует `title`, `summary`, `action_items`, `tags`, `due_at` и при явном запросе объединяет заметку с существующей (`target_note_id`).
  3. Каждый шаг можно перезапустить вручную в карточке заметки (`NoteDetailPanel.vue`), а `dedupeNotes()` в `notesStore.ts` исключает дубли при автослиянии.
- **Быстрые действия в карточке:** «Копировать списком» (с чекбоксами `☐`/`☑`) и «Добавить в календарь» (`.ics` с `due_at`).

---

## 3. Бэкенд (`apps/server`)

- **Стек:** FastAPI, SQLAlchemy 2.0 (async) + `asyncpg`, PostgreSQL, Pydantic v2, `httpx`, `imageio-ffmpeg`.
- **Автоинициализация схемы БД:** `ensure_schema_initialized()` в `deps.py` гарантирует создание таблиц (`users`, `notes`, `user_profiles`) и дополнительных индексов/колонок.
- **Идемпотентность:** уникальное поле `notes.client_id` гарантирует отсутствие дублей при повторных отправках очереди.
- **Эндпоинты AI и ручного управления:**
  - `POST /api/v1/notes/audio` — загрузка аудио и расшифровка (Шаг 1).
  - `POST /api/v1/notes/{id}/transcribe` — ручной перезапуск расшифровки.
  - `POST /api/v1/notes/{id}/structure` — структурирование через `GigaChat-3-Ultra` (Шаг 2).
  - `PATCH /api/v1/notes/{id}` — ручное редактирование `title`, `summary`, `tags`, `action_items`, `due_at`.
- **Персонализация AI:** таблица `user_profiles` (`GET/PUT /api/v1/profile`) хранит пользовательские инструкции, подставляемые в системный промпт `GigaChat-3-Ultra`.
