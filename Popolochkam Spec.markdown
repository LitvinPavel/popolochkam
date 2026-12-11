# По полочкам (`popolochkam`) — Исходная спецификация продукта

> **Актуальная архитектура и реализованный стек** описаны в [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md). Этот документ сохранён как исходное ТЗ проекта и обновлён под действующие технологии (Yandex SpeechKit v1 + Sber GigaChat-3-Ultra + PostgreSQL).

## 1. Суть продукта и ключевой сценарий

**Проблема:** мысли приходят в дороге (в машине, метро, без интернета или без VPN), а к моменту возвращения к компьютеру часть контекста забывается.

**Решение:** кроссплатформенное PWA-приложение **«По полочкам»** с фокусом на мгновенный офлайн-захват голоса и последующее автоматическое структурирование на собственном сервере.

**Базовый поток:**
1. Пользователь нажимает одну большую кнопку записи на телефоне без интернета и VPN.
2. Аудиофайл и метаданные (`client_id`, `recorded_at`, опциональный тег) сохраняются локально в `IndexedDB` со статусом `pending_sync`.
3. При появлении сети клиент отправляет несинхронизированные записи на сервер (идемпотентно по `client_id`, чтобы при обрывах не плодить дубли).
4. Сервер расшифровывает аудио через **Yandex SpeechKit v1**, затем структурирует текст через **Sber GigaChat-3-Ultra** в единый формат: заголовок, краткая выжимка, задачи, теги и уточняющие вопросы (`ai_questions`).
5. Клиент подтягивает готовые структурированные заметки.

---

## 2. Стек технологий

| Слой | Технология | Зачем выбрано |
| :--- | :--- | :--- |
| Frontend / UI | **Vue 3 + TypeScript + Vite + Pinia** | Кроссбраузерный веб и PWA, строгая типизация, быстрая разработка |
| Web Offline Storage | **IndexedDB** | Локальное хранение аудио-блобов, кэша заметок и очереди в браузере |
| Backend API | **Python 3.11+ / FastAPI** | Быстрый асинхронный API, SQLAlchemy 2.0 + `asyncpg` |
| ASR (Speech-to-Text) | **Yandex SpeechKit REST API v1** | Точное распознавание русской речи в РФ без VPN, поддержка `oggopus` и автоконвертации |
| LLM Structuring | **Sber GigaChat-3-Ultra** | Структурирование заметок, Q&A и еженедельный обзор на русском языке из РФ без VPN |
| База данных | **PostgreSQL (`asyncpg`)** | Надёжное хранение заметок, общих пространств и пользовательского контекста |
| Инфраструктура | **GitHub Pages (PWA) + Layero / Docker** | Работает из РФ без VPN |

---

## 3. Структура монорепозитория

```text
popolochkam/
├── apps/
│   ├── client/                         # Vue 3 + TypeScript + Capacitor
│   │   ├── src/
│   │   │   ├── assets/
│   │   │   ├── components/
│   │   │   │   ├── RecordButton.vue    # Крупная кнопка записи (Car/Quick mode)
│   │   │   │   ├── NoteCard.vue        # Карточка структурированной заметки
│   │   │   │   └── SyncBadge.vue       # Индикатор статуса (офлайн / в очереди / готово)
│   │   │   ├── services/
│   │   │   │   ├── storage/
│   │   │   │   │   ├── StorageAdapter.ts      # Единый интерфейс хранения
│   │   │   │   │   ├── WebStorageAdapter.ts   # IndexedDB / OPFS для браузера
│   │   │   │   │   └── NativeStorageAdapter.ts# @capacitor/filesystem для iOS/Android
│   │   │   │   ├── audio/
│   │   │   │   │   └── RecorderService.ts     # Запись аудио + проверка разрешений
│   │   │   │   └── sync/
│   │   │   │       └── SyncQueueService.ts    # Очередь отправки с ретраями и backoff
│   │   │   ├── stores/
│   │   │   │   └── notesStore.ts       # Pinia store: локальные + серверные заметки
│   │   │   ├── views/
│   │   │   │   ├── CaptureView.vue     # Главный экран быстрого захвата
│   │   │   │   ├── InboxView.vue       # Лента разобранных заметок и задач
│   │   │   │   └── AiQuestionsView.vue # Список вопросов для обсуждения с AI + copy 1-click
│   │   │   ├── App.vue
│   │   │   └── main.ts
│   │   ├── capacitor.config.ts
│   │   ├── package.json
│   │   └── vite.config.ts
│   │
│   └── server/                         # FastAPI + Yandex SpeechKit + GigaChat
│       ├── app/
│       │   ├── routers/
│       │   │   ├── notes.py            # Заметки, поиск, Q&A, дайджест и экспорт
│       │   │   ├── profile.py          # Профиль, память AI и привязка Telegram
│       │   │   ├── spaces.py           # Общие пространства и приглашения
│       │   │   ├── integrations.py     # Telegram webhook
│       │   │   └── auth_proxy.py       # Регистрация, вход, отзыв токенов
│       │   ├── services/
│       │   │   ├── ai_pipeline.py      # Yandex SpeechKit v1 + GigaChat-3-Ultra
│       │   │   ├── knowledge_service.py# Поиск, Q&A, связи и еженедельный обзор
│       │   │   ├── rag_service.py      # BM25 + стемминг
│       │   │   └── user_context_service.py
│       │   └── main.py
│       ├── Dockerfile
│       └── requirements.txt
│
├── docker-compose.yml                  # db (PostgreSQL) + server (fastapi)
├── .env.example
└── README.md
```

---

## 4. Модель данных и машина состояний

### Статусы записи (`status`)
1. `pending_sync` — записано локально на клиенте, ждёт интернета (только клиент).
2. `uploading` — в процессе отправки на сервер (только клиент).
3. `queued` — принято сервером, аудио/текст сохранены, ждёт обработки.
4. `transcribed` — распознано через Yandex SpeechKit, ждёт LLM.
5. `structured` — полностью обработано `GigaChat-3-Ultra`, готово к просмотру.
6. `failed` — ошибка распознавания или LLM (сохраняется `error_message` и исходные данные для ручного перезапуска).

### Поля заметки (`Note`)
* `id` (UUID, генерируется сервером)
* `client_id` (UUID, генерируется клиентом до отправки — ключ идемпотентности)
* `source` (`"app"` | `"shortcuts"` | `"watch"` | `"telegram"` — источник захвата)
* `recorded_at` (ISO 8601 timestamp — реальное время записи в дороге, а не время загрузки)
* `audio_path` (nullable string — путь к файлу на сервере; `null` для текстового ввода)
* `raw_transcript` (полный текст из SpeechKit или переданный текст)
* `title` (короткий заголовок от LLM)
* `summary` (суть мысли в 1–2 предложениях)
* `action_items` (JSON-массив задач: `{ "id": string, "text": string, "done": boolean }`)
* `ai_questions` (JSON-массив уточняющих вопросов при неясных деталях)
* `tags` (JSON-массив тегов/проектов, например `["работа", "идея"]`)
* `status` (enum)
* `error_message` (nullable string)
* `created_at` / `updated_at`

---

## 5. Основные эндпоинты API

Защищённые эндпоинты принимают `Authorization: Bearer <JWT>` (получается через `/api/auth/login` или `/api/auth/register`).

* `POST /api/v1/notes/audio` — загрузка аудио (`multipart/form-data`) и расшифровка через SpeechKit.
* `POST /api/v1/notes/text` — приём текста (в т.ч. из Apple Shortcuts / Watch) и структурирование через GigaChat.
* `GET /api/v1/notes` — список заметок, отсортированных по `recorded_at DESC`.
* `PATCH /api/v1/notes/{id}` — ручное редактирование карточки.
* `POST /api/v1/notes/{id}/structure` и `/transcribe` — ручной перезапуск шагов пайплайна.
* `GET /api/v1/notes?status=&tag=&limit=50&offset=0`
  * Возвращает список заметок, отсортированных по `recorded_at DESC`.
* `PATCH /api/v1/notes/{id}`
  * Позволяет вручную поправить текст, переключить галочку в `action_items` или изменить теги.
* `POST /api/v1/notes/{id}/reprocess`
  * Перезапуск пайплайна, если статус был `failed`.
* `GET /api/v1/ai-questions`
  * Возвращает плоский список необработанных вопросов для AI со ссылками на исходные заметки.

---

## 6. Мультиплатформенность, Apple Watch и адаптивность UI

1. **Интеграция с Apple Watch (без переписывания ядра):**
   * В `watchOS` нет WebView/Capacitor, поэтому веб-код на часах не запускается.
   * **Быстрый вариант без нативного кода (Фаза 1):** вынести на циферблат Apple Watch кнопку **Apple Shortcuts (Быстрые команды)**, которая диктует текст или пишет аудио и отправляет запрос с `Bearer <API_TOKEN>` на `POST /api/v1/notes/text` или `/notes/audio`.
   * **Нативный компаньон (Фаза 2):** в Xcode-проект, сгенерированный Capacitor (`ios/App`), добавляется отдельный `watchOS` таргет (1 экран с кнопкой записи на SwiftUI), который передаёт аудиофайл на iPhone через `WatchConnectivity` (`WCSession.transferFile`) полностью офлайн — а дальше его забирает `SyncQueueService`.
2. **Адаптивность под Apple, Android и Desktop:**
   * В `index.html` и CSS обязательно учитывать `viewport-fit=cover` и `env(safe-area-inset-top)` / `env(safe-area-inset-bottom)` для Dynamic Island, чёлки и нижней полосы iPhone.
   * Mobile-first компоновка: крупная кнопка записи в нижней трети экрана (зона большого пальца, удобно за рулём).
   * Адаптивная сетка: 1 колонка на смартфонах, 2 колонки (список заметок + детали/задачи/вопросы) на планшетах и десктопе.

---

## 7. Инструкция по поэтапной реализации (промпт-план для Antigravity)

Рекомендуется отдавать агенту задачи последовательно по шагам, проверяя работоспособность каждого этапа:

### Этап 1. Каркас и бэкенд-заглушка
* Инициализировать монорепозиторий (`apps/client`, `apps/server`, `docker-compose.yml`).
* Поднять FastAPI с SQLite, Bearer-авторизацией, моделью `Note` и эндпоинтами `/api/v1/notes/audio`, `/api/v1/notes/text`, `/api/v1/notes`, `/api/v1/notes/{id}`.
* На этапе 1 поставить mock-сервисы, чтобы сразу проверить загрузку аудио/текста и идемпотентность по `client_id`.

### Этап 2. Offline-First клиент на Vue 3
* Реализовать `StorageAdapter` (`WebStorageAdapter` на IndexedDB) и адаптивный UI с поддержкой `safe-area-inset`.
* Реализовать экран `CaptureView.vue` с крупной кнопкой записи и выбором быстрого тега.
* Реализовать `SyncQueueService.ts`: при появлении сети автоматически выгружать все записи со статусом `pending_sync` с экспоненциальным backoff.

### Этап 3. Интеграция SpeechKit и GigaChat на сервере
* Подключить Yandex SpeechKit REST API v1 и `imageio-ffmpeg` для конвертации аудиоформатов.
* Подключить `GigaChat-3-Ultra` с системным промптом и Pydantic-валидацией (`title`, `summary`, `action_items`, `ai_questions`, `tags`).

### Этап 4. Мобильная сборка (Capacitor) и полировка
* Добавить Capacitor в `apps/client`, реализовать `NativeStorageAdapter` через `@capacitor/filesystem` и проверку сети через `@capacitor/network`.
* Добавить экран `AiQuestionsView.vue` с кнопкой копирования вопросов в Markdown для вставки в Gemini.
* Настроить Apple Shortcut для быстрой диктовки с Apple Watch / iPhone в `/api/v1/notes/text`.
* Добавить экспорт заметок в `.md` (для совместимости с Obsidian / Second Brain).
