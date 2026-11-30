#!/usr/bin/env python3
"""
Zero-dependency GitHub Issues & Milestones CLI for popolochkam.
Reads GITHUB_TOKEN (or GH_TOKEN) and GITHUB_REPO from environment,
local .env, or ~/.config/popolochkam-agent.env without ever printing secrets.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

API_BASE = "https://api.github.com"
DEFAULT_REPO = "LitvinPavel/popolochkam"

STATUS_LABELS = {
    "backlog": ("status:backlog", "cfd3d7", "Отложенные идеи и задачи будущих этапов"),
    "todo": ("status:todo", "0e8a16", "Актуальная задача, готовая к взятию в работу"),
    "doing": ("status:doing", "fbca04", "Задача сейчас в работе"),
    "done": ("status:done", "1d76db", "Задача выполнена и проверена"),
    "canceled": ("status:canceled", "b60205", "Отменена или потеряла актуальность"),
}

EXTRA_LABELS = [
    ("epic", "5319e7", "Крупный блок / родительский эпик"),
    ("area:pwa", "0052cc", "Клиентская часть: Vue, PWA, IndexedDB"),
    ("area:backend", "006b75", "Серверная часть: FastAPI, PostgreSQL"),
    ("area:ai", "d93f0b", "ASR / LLM / промпты и структурирование"),
    ("area:shortcuts", "c2e0c6", "Мобильный ввод и Apple Shortcuts"),
    ("stage:mvp-0rub", "bfdadc", "Этап бесплатного MVP (0 ₽)"),
    ("stage:vps-v2", "d4c5f9", "Этап развития на VPS (v2)"),
]

DEFAULT_MILESTONES = [
    (
        "EPIC-1: Офлайн-ядро PWA и очередь синхронизации",
        "Надёжное сохранение в IndexedDB, очередь синхронизации и интеграция с сервером.",
    ),
    (
        "EPIC-2: Мобильный голосовой ввод и Apple Shortcuts",
        "Удобный голосовой ввод с телефона/часов и быстрые команды Apple Shortcuts.",
    ),
    (
        "EPIC-3: Тонкий бэкенд FastAPI + GigaChatService",
        "Контракты STTService и LLMService, интеграция с GigaChat и API заметок.",
    ),
    (
        "EPIC-4: Локальный STT и масштабирование (v2 на VPS)",
        "Подключение GigaAM ONNX + Silero VAD на VPS.",
    ),
]


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, val = line.split("=", 1)
        key = key.strip().upper()
        val = val.strip().strip('"').strip("'")
        if key:
            values[key] = val
    return values


def resolve_config() -> tuple[str, str]:
    repo_root = Path(__file__).resolve().parent.parent
    candidates = [
        repo_root / ".env",
        repo_root / "agent.env",
        Path.home() / ".config" / "popolochkam-agent.env",
    ]
    merged: dict[str, str] = {}
    for env_path in reversed(candidates):
        merged.update(load_env_file(env_path))

    token = (
        os.environ.get("GITHUB_TOKEN")
        or os.environ.get("GH_TOKEN")
        or merged.get("GITHUB_TOKEN")
        or merged.get("GH_TOKEN")
        or ""
    ).strip()

    repo = (
        os.environ.get("GITHUB_REPO")
        or merged.get("GITHUB_REPO")
        or DEFAULT_REPO
    ).strip()

    if not token:
        print(
            "Ошибка: не найден GITHUB_TOKEN (или GH_TOKEN) в окружении, .env или ~/.config/popolochkam-agent.env.",
            file=sys.stderr,
        )
        sys.exit(1)

    return token, repo


def gh_request(
    token: str,
    method: str,
    path: str,
    payload: dict[str, Any] | list[Any] | None = None,
) -> Any:
    url = f"{API_BASE}{path}"
    data = None
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "popolochkam-github-tasks",
    }
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            err_json = json.loads(body)
            msg = err_json.get("message", body)
        except json.JSONDecodeError:
            msg = body
        print(f"GitHub API HTTP {exc.code}: {msg}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as exc:
        print(f"Ошибка сети при обращении к GitHub API: {exc.reason}", file=sys.stderr)
        sys.exit(1)


def find_milestone_number(token: str, repo: str, title_or_num: str) -> int:
    if title_or_num.isdigit():
        return int(title_or_num)
    milestones = gh_request(token, "GET", f"/repos/{repo}/milestones?state=all&per_page=100")
    for m in milestones:
        if m["title"].lower() == title_or_num.lower() or title_or_num.lower() in m["title"].lower():
            return int(m["number"])
    print(f"Milestone '{title_or_num}' не найден в {repo}.", file=sys.stderr)
    sys.exit(1)


def cmd_ping(args: argparse.Namespace, token: str, repo: str) -> None:
    repo_info = gh_request(token, "GET", f"/repos/{repo}")
    issues = gh_request(token, "GET", f"/repos/{repo}/issues?state=all&per_page=1")
    print(f"OK: подключение к {repo_info['full_name']} работает (private={repo_info['private']}).")
    print(f"Issues доступны (открытых сейчас: {repo_info['open_issues_count']}, пример выборки: {len(issues)}).")


def cmd_bootstrap(args: argparse.Namespace, token: str, repo: str) -> None:
    existing_labels = {
        lbl["name"].lower(): lbl
        for lbl in gh_request(token, "GET", f"/repos/{repo}/labels?per_page=100")
    }
    all_labels = list(STATUS_LABELS.values()) + EXTRA_LABELS
    created_labels = 0
    for name, color, desc in all_labels:
        if name.lower() in existing_labels:
            continue
        gh_request(
            token,
            "POST",
            f"/repos/{repo}/labels",
            {"name": name, "color": color, "description": desc},
        )
        created_labels += 1

    existing_ms = {
        m["title"].lower(): m
        for m in gh_request(token, "GET", f"/repos/{repo}/milestones?state=all&per_page=100")
    }
    created_ms = 0
    for title, desc in DEFAULT_MILESTONES:
        if title.lower() in existing_ms:
            continue
        gh_request(
            token,
            "POST",
            f"/repos/{repo}/milestones",
            {"title": title, "description": desc, "state": "open"},
        )
        created_ms += 1

    print(f"Готово: создано меток — {created_labels}, создано эпиков (milestones) — {created_ms}.")


def cmd_list(args: argparse.Namespace, token: str, repo: str) -> None:
    params: dict[str, Any] = {"state": args.state, "per_page": args.limit}
    if args.label:
        params["labels"] = args.label
    if args.milestone:
        params["milestone"] = find_milestone_number(token, repo, args.milestone)

    query = urllib.parse.urlencode(params)
    items = gh_request(token, "GET", f"/repos/{repo}/issues?{query}")
    issues = [i for i in items if "pull_request" not in i]

    if args.json:
        print(json.dumps(issues, ensure_ascii=False, indent=2))
        return

    if not issues:
        print("Задач по заданному фильтру не найдено.")
        return

    for issue in issues:
        labels = ", ".join(l["name"] for l in issue.get("labels", []))
        ms = issue["milestone"]["title"] if issue.get("milestone") else "—"
        print(f"#{issue['number']} [{issue['state']}] {issue['title']} | labels: [{labels}] | epic: {ms}")


def cmd_view(args: argparse.Namespace, token: str, repo: str) -> None:
    issue = gh_request(token, "GET", f"/repos/{repo}/issues/{args.number}")
    comments = gh_request(token, "GET", f"/repos/{repo}/issues/{args.number}/comments?per_page=100")

    if args.json:
        print(json.dumps({"issue": issue, "comments": comments}, ensure_ascii=False, indent=2))
        return

    labels = ", ".join(l["name"] for l in issue.get("labels", [])) or "нет"
    ms = issue["milestone"]["title"] if issue.get("milestone") else "нет"
    print(f"# #{issue['number']}: {issue['title']}")
    print(f"- **Статус (GitHub):** {issue['state']}")
    print(f"- **Метки:** {labels}")
    print(f"- **Эпик (Milestone):** {ms}")
    print(f"- **URL:** {issue['html_url']}")
    print("\n## Описание\n")
    print(issue.get("body") or "_Описание отсутствует_")

    if comments:
        print("\n## Комментарии\n")
        for c in comments:
            author = c.get("user", {}).get("login", "unknown")
            print(f"### @{author} ({c.get('created_at', '')})\n{c.get('body', '')}\n")


def cmd_create(args: argparse.Namespace, token: str, repo: str) -> None:
    payload: dict[str, Any] = {"title": args.title, "body": args.body or ""}
    if args.labels:
        payload["labels"] = [x.strip() for x in args.labels.split(",") if x.strip()]
    if args.milestone:
        payload["milestone"] = find_milestone_number(token, repo, args.milestone)

    created = gh_request(token, "POST", f"/repos/{repo}/issues", payload)
    print(f"Создана задача #{created['number']}: {created['title']} -> {created['html_url']}")


def cmd_update(args: argparse.Namespace, token: str, repo: str) -> None:
    issue = gh_request(token, "GET", f"/repos/{repo}/issues/{args.number}")
    current_labels = [l["name"] for l in issue.get("labels", [])]
    patch_payload: dict[str, Any] = {}

    if args.status:
        status_key = args.status.lower()
        if status_key not in STATUS_LABELS:
            print(f"Неизвестный статус: {args.status}. Доступны: {', '.join(STATUS_LABELS)}", file=sys.stderr)
            sys.exit(1)
        new_status_label = STATUS_LABELS[status_key][0]
        filtered = [lbl for lbl in current_labels if not lbl.startswith("status:")]
        filtered.append(new_status_label)
        current_labels = filtered
        patch_payload["labels"] = current_labels
        patch_payload["state"] = "closed" if status_key in {"done", "canceled"} else "open"

    if args.add_label:
        for lbl in [x.strip() for x in args.add_label.split(",") if x.strip()]:
            if lbl not in current_labels:
                current_labels.append(lbl)
        patch_payload["labels"] = current_labels

    if args.remove_label:
        to_remove = {x.strip() for x in args.remove_label.split(",") if x.strip()}
        current_labels = [lbl for lbl in current_labels if lbl not in to_remove]
        patch_payload["labels"] = current_labels

    if patch_payload:
        updated = gh_request(token, "PATCH", f"/repos/{repo}/issues/{args.number}", patch_payload)
        print(f"Обновлена задача #{updated['number']}: state={updated['state']}, labels={[l['name'] for l in updated['labels']]}")

    if args.comment:
        gh_request(token, "POST", f"/repos/{repo}/issues/{args.number}/comments", {"body": args.comment})
        print(f"Добавлен комментарий к задаче #{args.number}.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="GitHub Issues CLI для проекта popolochkam")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("ping", help="Проверить подключение к репозиторию и права токена")
    sub.add_parser("bootstrap", help="Создать стандартные status/area/stage метки и стартовые эпики (milestones)")

    p_list = sub.add_parser("list", help="Список задач с фильтрацией")
    p_list.add_argument("--state", default="open", choices=["open", "closed", "all"])
    p_list.add_argument("--label", help="Фильтр по меткам через запятую (например, status:todo)")
    p_list.add_argument("--milestone", help="Номер или часть названия эпика (milestone)")
    p_list.add_argument("--limit", type=int, default=30)
    p_list.add_argument("--json", action="store_true")

    p_view = sub.add_parser("view", help="Получить полный контекст задачи в Markdown")
    p_view.add_argument("number", type=int, help="Номер Issue")
    p_view.add_argument("--json", action="store_true")

    p_create = sub.add_parser("create", help="Создать новую задачу (Issue)")
    p_create.add_argument("--title", required=True)
    p_create.add_argument("--body", default="")
    p_create.add_argument("--labels", help="Метки через запятую, например: status:todo,area:backend")
    p_create.add_argument("--milestone", help="Номер или часть названия эпика (milestone)")

    p_update = sub.add_parser("update", help="Обновить статус, метки и/или добавить комментарий")
    p_update.add_argument("number", type=int, help="Номер Issue")
    p_update.add_argument("--status", choices=list(STATUS_LABELS.keys()))
    p_update.add_argument("--add-label", help="Добавить метки через запятую")
    p_update.add_argument("--remove-label", help="Убрать метки через запятую")
    p_update.add_argument("--comment", help="Текст комментария")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    token, repo = resolve_config()

    handlers = {
        "ping": cmd_ping,
        "bootstrap": cmd_bootstrap,
        "list": cmd_list,
        "view": cmd_view,
        "create": cmd_create,
        "update": cmd_update,
    }
    handlers[args.command](args, token, repo)


if __name__ == "__main__":
    main()
