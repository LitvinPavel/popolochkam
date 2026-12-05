# По полочкам (`popolochkam`)

Offline-first PWA-приложение для мгновенного захвата мыслей (голос, текст, Apple Shortcuts) и их автоматического структурирования в карточки Second Brain: выжимка, список задач с быстрым копированием, теги, срок/событие для календаря (`.ics`) и авто-слияние с существующими заметками.

> Единственный источник правды по задачам — [GitHub Issues](https://github.com/LitvinPavel/popolochkam/issues). Архитектура описана в [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md).

## Продакшн-инфраструктура (доступна из РФ без VPN)

- **Фронтенд (PWA)**: [https://pvlitvin.ru](https://pvlitvin.ru) — GitHub Pages (`.github/workflows/pages.yml` + `apps/client/public/CNAME`).
- **Бэкенд (API)**: `https://popolochkam-main.layero.app` — FastAPI на [Layero](https://layero.ru) (`apps/server`).
- **База данных и авторизация**: PostgreSQL (внешняя БД, например Neon / Supabase Pooler) + локальная HS256 JWT-авторизация (`/api/auth/*`, таблица `users`).
- **AI-пайплайн**:
  - **Расшифровка аудио (STT)**: Yandex SpeechKit REST API v1 (`oggopus` напрямую или автоконвертация через `imageio-ffmpeg` в `lpcm`).
  - **Структурирование (LLM)**: Sber `GigaChat-3-Ultra` (`https://api.giga.chat/v1/chat/completions`).

## Структура проекта

```text
popolochkam/
├── apps/
│   ├── client/          # Vue 3 + TypeScript + Vite + Pinia + PWA (GitHub Pages)
│   └── server/          # FastAPI + SQLAlchemy async + asyncpg + PostgreSQL (Layero)
├── .github/workflows/
│   └── pages.yml        # Автодеплой фронтенда на GitHub Pages (pvlitvin.ru)
├── docs/
│   ├── ARCHITECTURE.md  # Актуальная архитектура и 2-шаговый пайплайн
│   └── github-workflow-integration.md
├── scripts/
│   └── github_tasks.py  # CLI для синхронизации с GitHub Issues
├── .env.example         # Шаблон переменных окружения сервера
├── layero.json          # Конфиг сборки Python-бэкенда на Layero
└── docker-compose.yml   # Локальный запуск с PostgreSQL 16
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
