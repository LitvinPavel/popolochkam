# По полочкам (`popolochkam`) — Архитектура и ТЗ проекта (Offline-First Voice Notes + Second Brain)

Документ подготовлен для быстрого старта разработки и передачи в AI-агента (Antigravity) в качестве базовой спецификации.

## 1. Суть продукта и ключевой сценарий

**Проблема:** мысли приходят в дороге (в машине, метро, без интернета или без VPN), а к моменту возвращения к компьютеру часть контекста забывается.

**Решение:** кроссплатформенное приложение **«По полочкам»** (Web + Android/iOS, позже Desktop и умные часы) с фокусом на мгновенный офлайн-захват голоса и последующее автоматическое структурирование на собственном сервере.

**Базовый поток (MVP):**
1. Пользователь нажимает одну большую кнопку записи на телефоне без интернета и VPN.
2. Аудиофайл и метаданные (`client_id`, `recorded_at`, опциональный тег) сохраняются локально со статусом `pending_sync`.
3. При появлении сети клиент отправляет несинхронизированные записи на сервер (идемпотентно по `client_id`, чтобы при обрывах не плодить дубли).
4. Сервер прогоняет аудио через русскую офлайн-модель распознавания речи [`GigaAM`](https://github.com/salute-developers/GigaAM) (ONNX), затем структурирует текст через LLM в единый формат: краткая выжимка, задачи, теги и отдельный блок «Вопросы для AI».
5. Клиент подтягивает готовые структурированные заметки.

---

## 2. Стек технологий

| Слой | Технология | Зачем выбрано |
| :--- | :--- | :--- |
| Frontend / UI | **Vue 3 + TypeScript + Vite + Pinia** | Кроссбраузерный веб, строгая типизация, быстрая разработка |
| Mobile Bridge | **[Capacitor](https://capacitorjs.com/docs/apis/filesystem)** | Нативный доступ к ФС телефона (`@capacitor/filesystem`) и фоновой записи без ограничений браузера |
| Desktop (Фаза 2) | **[`capacitor-tauri`](https://github.com/capawesome-team/capacitor-tauri)** или **[`capacitor-electron`](https://github.com/capawesome-team/capacitor-electron)** | Сборка того же кода под macOS, Windows и Linux |
| Web Offline Storage | **[IndexedDB / OPFS](https://developer.mozilla.org/en-US/docs/Web/API/Storage_API/Storage_quotas_and_eviction_criteria)** | Локальное хранение аудио-блобов и очереди в браузере на десктопе |
| Backend API | **Python 3.11+ / FastAPI** | Единая экосистема с `GigaAM`, простая асинхронная очередь задач |
| ASR (Speech-to-Text) | **[`GigaAM`](https://github.com/salute-developers/GigaAM) (ONNX)** | Высокое качество распознавания русской речи, работает локально на CPU без облачных API |
| LLM Structuring | **Адаптер (OpenAI-compatible / GigaChat / YandexGPT / Ollama)** | Лёгкое переключение между облачным API и локальной моделью |
| База данных | **SQLite (MVP) -> PostgreSQL** | Нулевая сложность деплоя на старте, простой переезд при росте |
| Инфраструктура | **Docker Compose + Nginx/Caddy** | Запуск на одном недорогом VPS в РФ без VPN |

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
│   └── server/                         # FastAPI + GigaAM + LLM Worker
│       ├── app/
│       │   ├── api/
│       │   │   └── v1/
│       │   │       ├── notes.py        # Эндпоинты загрузки аудио/текста и получения заметок
│       │   │       └── health.py
│       │   ├── core/
│       │   │   ├── auth.py             # Проверка Bearer API-токена
│       │   │   ├── config.py           # Настройки через Pydantic Settings (.env)
│       │   │   └── database.py         # Подключение к SQLite / PostgreSQL
│       │   ├── models/
│       │   │   └── note.py             # SQLAlchemy / SQLModel модели
│       │   ├── schemas/
│       │   │   └── note.py             # Pydantic схемы запросов и ответов
│       │   ├── services/
│       │   │   ├── asr_service.py      # Обёртка над GigaAM ONNX + ffmpeg конвертация
│       │   │   ├── llm_service.py      # Промпт и парсинг JSON-структуры от LLM
│       │   │   └── pipeline.py         # Фоновая обработка: audio/text -> structured JSON
│       │   └── main.py
│       ├── Dockerfile
│       └── requirements.txt
│
├── docker-compose.yml                  # client (nginx) + server (fastapi) + volumes
├── .env.example
└── README.md
```

---

## 4. Модель данных и машина состояний

### Статусы записи (`status`)
1. `pending_sync` — записано локально на клиенте, ждёт интернета (только клиент).
2. `uploading` — в процессе отправки на сервер (только клиент).
3. `queued` — принято сервером, аудио/текст сохранены, ждёт очереди на обработку.
4. `transcribed` — распознано через `GigaAM`, ждёт LLM.
5. `structured` — полностью обработано, готово к просмотру.
6. `failed` — ошибка распознавания или LLM (сохраняется `error_message` для ручного перезапуска).

### Поля заметки (`Note`)
* `id` (UUID, генерируется сервером)
* `client_id` (UUID, генерируется клиентом до отправки — ключ идемпотентности)
* `source` (`"app"` | `"shortcuts"` | `"watch"` | `"telegram"` — источник захвата)
* `recorded_at` (ISO 8601 timestamp — реальное время записи в дороге, а не время загрузки)
* `audio_path` (nullable string — путь к файлу на сервере или локально на клиенте; `null` для текстового ввода)
* `raw_transcript` (полный текст из `GigaAM` или переданный текст)
* `title` (короткий заголовок от LLM)
* `summary` (суть мысли в 1–2 предложениях)
* `action_items` (JSON-массив задач: `{ "text": string, "done": boolean }`)
* `ai_questions` (JSON-массив вопросов, которые пользователь хотел обсудить с AI)
* `tags` (JSON-массив тегов/проектов, например `["работа", "идея"]`)
* `status` (enum)
* `error_message` (nullable string)
* `created_at` / `updated_at`

---

## 5. Минимальный API-контракт (MVP)

Все защищённые эндпоинты принимают заголовок `Authorization: Bearer <API_TOKEN>` (личный токен из `.env` для MVP — это позволяет подключать любые внешние клиенты вроде Apple Shortcuts или Telegram-бота без сложного OAuth).

* `POST /api/v1/notes/audio`
  * Принимает `multipart/form-data`: `file` (аудио), `client_id` (UUID), `recorded_at` (datetime), `hint_tag` (опционально), `source` (опционально).
  * Если запись с таким `client_id` уже есть в БД — возвращает существующую заметку (`200 OK`) без повторной постановки в очередь.
  * Иначе сохраняет файл, создаёт запись со статусом `queued`, запускает `BackgroundTasks` (или воркер) и возвращает `202 Accepted`.
* `POST /api/v1/notes/text`
  * Принимает JSON: `{ "text": string, "client_id": UUID, "recorded_at": datetime, "hint_tag"?: string, "source"?: string }`.
  * Пропускает этап `GigaAM` и сразу ставит заметку в LLM-пайплайн на структурирование (идеально для диктовки через Apple Shortcuts на Apple Watch, Siri или быстрого текстового инпута).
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
* На этапе 1 вместо реальных `GigaAM` и LLM поставить mock-сервисы, чтобы сразу проверить загрузку аудио/текста и идемпотентность по `client_id`.

### Этап 2. Offline-First клиент на Vue 3
* Реализовать `StorageAdapter` (сначала `WebStorageAdapter` на IndexedDB/OPFS) и адаптивный UI с поддержкой `safe-area-inset`.
* Реализовать экран `CaptureView.vue` с крупной кнопкой записи (удобно нажимать за рулём) и выбором опционального быстрого тега.
* Реализовать `SyncQueueService.ts`: при появлении сети (`navigator.onLine` / событие `online`) автоматически выгружать все записи со статусом `pending_sync` с экспоненциальным backoff при ошибках.

### Этап 3. Интеграция GigaAM и LLM на сервере
* Подключить [`GigaAM`](https://github.com/salute-developers/GigaAM) (ONNX) и `ffmpeg` (конвертация входящих `.webm`/`.m4a`/`.ogg` в 16kHz mono WAV перед распознаванием).
* Подключить LLM-сервис с системным промптом, возвращающим строгий JSON (`title`, `summary`, `action_items`, `ai_questions`, `tags`).

### Этап 4. Мобильная сборка (Capacitor) и полировка
* Добавить Capacitor в `apps/client`, реализовать `NativeStorageAdapter` через `@capacitor/filesystem` и проверку сети через `@capacitor/network`.
* Добавить экран `AiQuestionsView.vue` с кнопкой копирования вопросов в Markdown для вставки в Gemini.
* Настроить Apple Shortcut для быстрой диктовки с Apple Watch / iPhone в `/api/v1/notes/text`.
* Добавить экспорт заметок в `.md` (для совместимости с Obsidian / Second Brain).
