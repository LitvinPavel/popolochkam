# По полочкам (`popolochkam`) — Прогресс реализации

Документ отслеживает текущий статус разработки по [спецификации](Popolochkam%20Spec.markdown) и дорожной карте микрозадач.

**Текущая стадия:** Микрозадача 1 завершена ✅ → Готово к обсуждению дизайна и переходу к Микрозадаче 2  
**Последнее обновление:** 2026-11-30

---

## Статус по микрозадачам

| № | Микрозадача | Статус | Что сделано |
| :--- | :--- | :--- | :--- |
| 1 | **UI-прототип и дизайн (`apps/client`)** | ✅ Готово | Каркас Vue 3 + TS + Pinia + Router, экраны `Capture`, `Inbox`, `AiQuestions`, адаптивный 1/2-колоночный layout, Car Mode кнопка записи, тёмная/светлая тема, проверка `vue-tsc` + `vite build` |
| 2 | **Offline-First ядро клиента + PWA** | ⚪ Не начато | `WebStorageAdapter` (IndexedDB), `RecorderService` (`webm`/`mp4` + `WakeLock`), `SyncQueueService`, `vite-plugin-pwa`, unit-тесты |
| 3 | **Backend-каркас + PostgreSQL + Docker** | ⚪ Не начато | FastAPI, PostgreSQL 16, модель `Note`, Bearer auth, DB-воркер, mock ASR/LLM, Docker Compose, `pytest` |
| 4 | **Интеграция клиента и сервера** | ⚪ Не начато | Подключение `VITE_API_BASE_URL`, реальная синхронизация, polling статусов, воспроизведение аудио с сервера |
| 5 | **Интеграция `GigaAM` (ONNX + VAD)** | ⚪ Не начато | `ffmpeg` (16kHz mono WAV), Silero VAD + `GigaAM` ONNX |
| 6 | **LLM-адаптеры** | ⚪ Не начато | `OpenAI-compatible`, `YandexGPT`, `GigaChat`, строгий JSON + проброс тегов |
| 7 | **Capacitor + Apple Shortcuts** | ⚪ Не начато | `NativeStorageAdapter` (`@capacitor/filesystem`), `@capacitor/network`, гайд по Apple Shortcuts |

---

## Чек-лист по спецификации

### 1. Frontend (`apps/client`)
- [x] Монорепозиторий `apps/client` (Vue 3 + TypeScript + Vite + Pinia + pnpm)
- [x] Поддержка `viewport-fit=cover` и `env(safe-area-inset-*)`
- [x] Адаптивная сетка: 1 колонка (mobile) / 2 колонки (tablet & desktop)
- [x] `CaptureView.vue` + `RecordButton.vue` (Car/Quick mode, быстрые теги, быстрый текст)
- [x] `InboxView.vue` + `NoteCard.vue` + панель деталей (фильтры, задачи `action_items`, вопросы, экспорт в `.md`)
- [x] `AiQuestionsView.vue` (агрегированный список вопросов, отметка «Обсуждено», 1-click копирование в Markdown)
- [x] `SyncBadge.vue` (визуализация статусов сети и очереди)
- [ ] `WebStorageAdapter.ts` (IndexedDB для аудио-блобов и кэша заметок)
- [ ] `RecorderService.ts` (реальная запись с микрофона + `WakeLock`)
- [ ] `SyncQueueService.ts` (автосинк при появлении сети + экспоненциальный backoff)
- [ ] Подключение к реальному API (`VITE_API_BASE_URL`)
- [ ] Capacitor (`NativeStorageAdapter`, `@capacitor/network`)

### 2. Backend (`apps/server`)
- [ ] FastAPI + PostgreSQL 16 + SQLAlchemy
- [ ] Bearer-авторизация (`Authorization: Bearer <API_TOKEN>`)
- [ ] Эндпоинты `/api/v1/notes/audio`, `/notes/text`, `/notes`, `/notes/{id}`, `/notes/{id}/audio`, `/notes/{id}/reprocess`, `/ai-questions`, `/health`
- [ ] Идемпотентность по `client_id`
- [ ] DB-backed фоновый воркер и машина состояний (`queued` -> `transcribed` -> `structured` / `failed`)
- [ ] `GigaAM` ONNX + Silero VAD + `ffmpeg`
- [ ] LLM-адаптеры: `OpenAI-compatible`, `YandexGPT`, `GigaChat`

### 3. Инфраструктура и документация
- [x] `PROGRESS.md`, `README.md`, `.env.example`, `.gitignore`
- [ ] `docker-compose.yml` (`postgres` + `server` + `client`)
- [ ] Инструкция по Apple Shortcuts (iPhone / Apple Watch)
