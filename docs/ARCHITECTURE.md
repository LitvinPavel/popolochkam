# Архитектура «По полочкам» (`popolochkam`)

## 1. Обзор и Zero-Cost MVP (Stage 1)

Приложение построено по принципу **Offline-First**: пользователь никогда не ждёт сеть или ответ нейросети в момент фиксации мысли.

```text
[PWA / Apple Shortcuts]
        │
        ▼
[IndexedDB (WebStorageAdapter)] ──(оптимистичный UI сразу)──▶ [Экран Inbox / Capture]
        │
        │  SyncQueueService (online / visibilitychange / backoff + jitter)
        ▼
[Vercel Edge Rewrite (/api/* -> Backend)]  (same-origin, без CORS на мобильном)
        │
        ▼
[FastAPI (apps/server)] ──(idempotent client_id)──▶ [PostgreSQL 16]
        │
        ▼
[Background Worker (FOR UPDATE SKIP LOCKED)]
   ├── Audio: STTService (pass-through / Groq Whisper в MVP; GigaAM ONNX в v2)
   └── Text:  LLMService (GigaChat-2-Pro / Max -> строгий JSON)
        │
        ▼
[Client Polling (2.5s пока статус queued | transcribed)] ──▶ [Обновление карточки]
```

---

## 2. Клиент (`apps/client`)

- **Стек:** Vue 3 (Composition API, `<script setup>`), TypeScript, Pinia, Vue Router, `vite-plugin-pwa`.
- **Единая точка записи в очередь:** `useRecorder.ts` только записывает звук и возвращает `RecordedAudio`; постановку в очередь (`enqueue`), сохранение аудио-блоба и оптимистичный UI выполняют `notesStore.addVoiceNote` / `addTextNote`.
- **Транспортный слой:**
  - Если `VITE_API_BASE_URL` пуст — используется `MockSyncTransport` (автономное демо без бэкенда).
  - Если `VITE_API_BASE_URL` задан (например, `/api/v1` на Vercel или `http://localhost:8000` локально) — используется `ApiSyncTransport`.
- **Жизненный цикл карточки:**
  - Локально: `pending_sync` → `uploading` → после ответа сервера заменяется серверной записью (`queued` / `transcribed` / `structured` / `failed`), а локальный аудио-блоб в IndexedDB удаляется.
  - Активные серверные статусы (`queued`, `transcribed`) обновляются через polling в `notesStore.ts`.

---

## 3. Бэкенд (`apps/server`)

- **Стек:** FastAPI, SQLAlchemy 2.0 (async) + `asyncpg`, Alembic, PostgreSQL 16, Pydantic v2.
- **Идемпотентность:** уникальное поле `notes.client_id` гарантирует отсутствие дублей при повторных отправках очереди или сетевых ретраях.
- **Фоновая обработка:** `worker.py` забирает `queued`-заметки через `SELECT ... FOR UPDATE SKIP LOCKED`, прогоняет через `STTService` и `LLMService`, после чего переводит статус в `structured` (или `failed` с `error_message`).
- **Ручное редактирование и переобработка:**
  - `PATCH /api/v1/notes/{id}` позволяет мгновенно поправить `title`, `summary`, `tags`, `action_items`, `ai_questions` без перезапуска LLM.
  - `POST /api/v1/notes/{id}/reprocess` принимает обновлённые теги и переводит заметку в `queued`.

---

## 4. Эволюция в v2 (VPS)

После обкатки MVP на связке **Vercel (PWA) + лёгкий FastAPI/Postgres + GigaChat API**:
- Подключение локального `GigaAMLocalAdapter` (`GigaAM` ONNX + `Silero VAD` + `ffmpeg`) на VPS (2 vCPU / 4 GB RAM).
- Нативная обёртка Capacitor (`NativeStorageAdapter` + `@capacitor/network`) для iOS.
