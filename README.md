# По полочкам (`popolochkam`)

Offline-first PWA-приложение для мгновенного захвата мыслей (голос, текст, Apple Shortcuts) и их автоматического структурирования в единый формат: выжимка, задачи, теги и вопросы для AI.

> Единственный источник правды по задачам — [GitHub Issues](https://github.com/LitvinPavel/popolochkam/issues). Текущий прогресс отражён в [`PROGRESS.md`](./PROGRESS.md), архитектура — в [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md).

## Структура проекта

```text
popolochkam/
├── apps/
│   ├── client/          # Vue 3 + TypeScript + Vite + Pinia + PWA (vercel.json)
│   └── server/          # FastAPI + PostgreSQL 16 + Alembic + фоновый воркер
├── docs/
│   ├── ARCHITECTURE.md  # Актуальная архитектура (Zero-Cost MVP и v2 VPS)
│   └── github-workflow-integration.md
├── scripts/
│   └── github_tasks.py  # CLI для синхронизации с GitHub Issues
├── docker-compose.yml
└── PROGRESS.md
```

## Быстрый старт (PWA-клиент)

```bash
cd apps/client
pnpm install
pnpm dev
```

Без `VITE_API_BASE_URL` клиент работает в автономном мок-режиме (`MockSyncTransport`). Для подключения к серверу задай:

```env
VITE_API_BASE_URL=http://localhost:8000
VITE_API_TOKEN=TEST_TOKEN
```

Проверка типов, тестов и сборки:

```bash
pnpm --filter @popolochkam/client typecheck
pnpm --filter @popolochkam/client test
pnpm --filter @popolochkam/client build
```

## Быстрый старт (бэкенд в Docker)

```bash
docker compose up --build
docker compose exec -e TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@db:5432/popolochkam server pytest -v
```

## Деплой PWA на Vercel (0 ₽)

1. Подключи репозиторий в Vercel с Root Directory `apps/client`.
2. В `apps/client/vercel.json` укажи URL своего FastAPI-бэкенда в `rewrites` для `/api/:path*`.
3. В Environment Variables Vercel задай `VITE_API_BASE_URL=/api/v1` — запросы пойдут same-origin без CORS.
