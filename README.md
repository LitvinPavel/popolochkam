# По полочкам (`popolochkam`)

Offline-first PWA-приложение для мгновенного захвата мыслей (голос, текст, Apple Shortcuts, Telegram-бот) и их автоматического структурирования в карточки Second Brain: выжимка, список задач с быстрым копированием, теги, срок/событие для календаря (`.ics`), общие пространства и умный поиск по базе знаний.

> Единственный источник правды по задачам — [GitHub Issues](https://github.com/LitvinPavel/popolochkam/issues). Актуальная архитектура описана в [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md).

## Основные возможности

- **Offline-First запись и синхронизация:** локальное сохранение аудио и текста в IndexedDB с очередью `SyncQueueService`, прозрачным 5-ступенчатым статусом и автопаузой при сворачивании на мобильных устройствах.
- **2-шаговый AI-пайплайн:**
  - **STT:** Yandex SpeechKit REST API v1 (`oggopus` напрямую или автоконвертация через `imageio-ffmpeg` в `lpcm`).
  - **LLM:** Sber `GigaChat-3-Ultra` с Pydantic-валидацией, персональными инструкциями и автоизвлечением контекста (RAG на базе BM25 + стемминга).
- **Умная работа с базой знаний:**
  - Семантический BM25-поиск и режим Q&A **«Спросить у заметок»** с кликабельными ссылками на источники.
  - **«Хронология темы»** в карточке заметки (связанные записи по проекту/теме).
  - **«Обзор недели»** (AI-дайджест со статистикой, открытыми задачами и идеями к развитию).
- **Совместная работа и внешние каналы:** общие пространства по приглашению, Apple Shortcuts для iPhone/Apple Watch ([`docs/APPLE_SHORTCUTS.md`](./docs/APPLE_SHORTCUTS.md)), Telegram-бот, экспорт в Obsidian/Notion (`.zip` / `.md`) и календарь задач (`.ics`).

## Продакшн-инфраструктура (доступна из РФ без VPN)

- **Фронтенд (PWA)**: [https://pvlitvin.ru](https://pvlitvin.ru) — GitHub Pages (`.github.com` workflow + `apps/client/public/CNAME`).
- **Бэкенд (API)**: `https://popolochkam-main.layero.app` — FastAPI на [Layero](https://layero.ru) (`apps/server`).
- **База данных и авторизация**: PostgreSQL (Neon / Supabase Pooler) + локальная HS256 JWT-авторизация (`/api/auth/*`, `token_version` отзыв токенов).

## Структура проекта

```text
popolochkam/
├── apps/
│   ├── client/                   # Vue 3 + TypeScript + Vite + Pinia + PWA
│   └── server/                   # FastAPI + SQLAlchemy async + asyncpg + PostgreSQL
├── .github/workflows/
│   └── pages.yml                 # Автодеплой фронтенда на GitHub Pages
├── docs/
│   ├── ARCHITECTURE.md           # Актуальная архитектура, пайплайн и ограничения
│   ├── APPLE_SHORTCUTS.md        # Настройка быстрой команды для iPhone и Apple Watch
│   ├── MOBILE_PWA_CHECKLIST.md   # Чеклист тестирования PWA на iOS / Android
│   ├── PRIVACY_POLICY.md         # Политика обработки и хранения данных
│   └── github-workflow-integration.md
├── scripts/
│   └── github_tasks.py           # CLI для синхронизации с GitHub Issues
├── .env.example                  # Шаблон переменных окружения сервера
├── layero.json                   # Конфиг сборки Python-бэкенда на Layero
└── docker-compose.yml            # Локальный запуск с PostgreSQL 16
```

## Быстрый старт (PWA-клиент)

```bash
cd apps/client
pnpm install
pnpm dev
```

Без `VITE_API_BASE_URL` клиент работает в автономном мок-режиме (`MockSyncTransport`). Для подключения к серверу задай:

```env
VITE_API_BASE_URL=http://localhost:8000/api
VITE_ANDROID_APK_URL=/downloads/popolochkam.apk
```

Проверка типов, тестов и сборки:

```bash
pnpm --filter @popolochkam/client typecheck
pnpm --filter @popolochkam/client test
pnpm --filter @popolochkam/client build
```

## Быстрый старт (бэкенд локально / Docker)

```bash
docker compose up --build
docker compose exec -e TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@db:5432/popolochkam server pytest -v
```

Для запуска бэкенда на Layero и настройки переменных окружения используй шаблон [`.env.example`](./.env.example).
