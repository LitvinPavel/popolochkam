# По полочкам (`popolochkam`)

Offline-first приложение для мгновенного захвата голосовых мыслей и их автоматического структурирования в единый формат (выжимка, задачи, теги, вопросы для AI).

> Текущий прогресс реализации отслеживается в [`PROGRESS.md`](./PROGRESS.md), исходная спецификация — в [`Popolochkam Spec.markdown`](./Popolochkam%20Spec.markdown).

## Структура проекта

```text
Popolochkam/
├── apps/
│   ├── client/          # Vue 3 + TypeScript + Vite + Pinia (+ Capacitor в фазе мобильной сборки)
│   └── server/          # FastAPI + PostgreSQL + GigaAM (ONNX) + LLM-адаптеры (в разработке)
├── PROGRESS.md          # Живой трекер выполнения спецификации
├── .env.example         # Шаблон переменных окружения
└── Popolochkam Spec.markdown
```

## Быстрый старт (UI-прототип)

```bash
cd apps/client
pnpm install
pnpm dev
```

Проверка типов и сборка:

```bash
pnpm typecheck
pnpm build
```
