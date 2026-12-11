# Процесс ведения задач и контекста через GitHub (`popolochkam`)

Чтобы не терять актуальные задачи в чатах и переписках, источником правды по разработке выступает **GitHub** (Issues + Milestones/Epics + REST API) для репозитория `LitvinPavel/popolochkam`.

---

## 1. Настройка токена и проверка подключения

1. Убедись, что реальный токен (`github_pat_...`) лежит в локальном `.env` (в корне проекта, файл уже добавлен в `.gitignore`) или в `~/.config/popolochkam-agent.env`:
   ```env
   GITHUB_TOKEN=github_pat_...
   GITHUB_REPO=LitvinPavel/popolochkam
   ```
2. Проверь подключение без вывода токена:
   ```bash
   python3 scripts/github_tasks.py ping
   ```
3. Инициализируй набор меток и стартовых эпиков (`EPIC-1` .. `EPIC-4`):
   ```bash
   python3 scripts/github_tasks.py bootstrap
   ```

---

## 2. Структура задач, эпиков и статусов

### Иерархия
* **Эпик (`Milestone` или родительский `Issue` с меткой `epic`):**
  * `EPIC-1: Офлайн-ядро PWA и очередь синхронизации`
  * `EPIC-2: Мобильный голосовой ввод и Apple Shortcuts`
  * `EPIC-3: Тонкий бэкенд FastAPI + GigaChatService`
  * `EPIC-4: Локальный STT и масштабирование (v2 на VPS)`
* **Микрозадача (`Issue`):** атомарная задача с целью, затронутыми файлами и `Definition of Done`.

### Статусы (Labels)
* `status:backlog` — отложенные идеи и будущие этапы (например, локальный STT на отдельном VPS).
* `status:todo` — актуальная задача, готовая к взятию в работу.
* `status:doing` — задача сейчас в работе.
* `status:done` — задача выполнена и проверена (Issue закрывается).
* `status:canceled` — задача отменена или потеряла актуальность при изменении архитектуры (закрывается с сохранением истории).

### Дополнительные метки
* Области: `area:pwa`, `area:backend`, `area:ai`, `area:shortcuts`
* Этапы: `stage:mvp-0rub`, `stage:vps-v2`

---

## 3. Команды для работы с задачами (для человека и ИИ-агентов)

* **Список актуальных задач в работу:**
  ```bash
  python3 scripts/github_tasks.py list --label status:todo
  ```
* **Забрать полный контекст задачи `#12` в Markdown (для `Planner` / `Explorer` / `Worker`):**
  ```bash
  python3 scripts/github_tasks.py view 12
  ```
* **Создать новую микрозадачу:**
  ```bash
  python3 scripts/github_tasks.py create \
    --title "Подключить ApiSyncTransport на клиенте" \
    --labels "status:todo,area:pwa,stage:mvp-0rub" \
    --milestone "EPIC-1" \
    --body "## Цель\n...\n\n## Definition of Done\n- ..."
  ```
* **Перевести задачу в работу или закрыть с отчётом:**
  ```bash
  python3 scripts/github_tasks.py update 12 --status doing
  python3 scripts/github_tasks.py update 12 --status done --comment "Реализовано в ApiSyncTransport.ts, тесты прошли."
  ```
