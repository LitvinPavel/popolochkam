---
name: github-issue-context
description: Fetch full context, labels, milestone (epic), and comments for a GitHub Issue by its number, list open tasks, or update issue status. Use whenever the user specifies a task or issue number (e.g. "#1", "issue 7", "задача 3"), asks to pull context from GitHub Issues, or asks to change a task status.
---
# github-issue-context

Retrieve complete task context (title, description, status labels, epic/milestone, and comments) from GitHub Issues by issue number so you work from verified requirements rather than guessing from chat history.

## When to Use

- The user references an issue or task by number (e.g. `#1`, `issue 7`, `задача 3`) and asks to inspect, explain, or implement it.
- The user asks to list current tasks (`status:todo`, `status:doing`, `status:backlog`) or check what is in an epic.
- You finish or start work on a tracked issue and need to update its `status:*` label or post a summary comment.

## Steps

1. Locate the project root and verify the task CLI exists (`scripts/github_tasks.py`). Run commands from the project root so local `.env` or `agent.env` files are discovered automatically.
2. Fetch the full issue context in Markdown using the CLI:

   ```bash
   python3 scripts/github_tasks.py view <issue_number>
   ```

   Pass `--json` if you need structured fields for downstream processing.
3. If `scripts/github_tasks.py` is not present in the current project, query the GitHub REST API directly (`GET /repos/{owner}/{repo}/issues/<issue_number>` and `/comments`) reading `GITHUB_TOKEN` or `GH_TOKEN` from environment variables, `.env`, `agent.env`, or `~/.config/popolochkam-agent.env`.
4. Read the returned description, `Definition of Done`, labels, and comments in full before inspecting code or planning edits.
5. When listing tasks or filtering by status/epic, use:

   ```bash
   python3 scripts/github_tasks.py list --label status:todo
   python3 scripts/github_tasks.py list --milestone "EPIC-1"
   ```

6. When starting or completing a task, update its status and add a concise report comment:

   ```bash
   python3 scripts/github_tasks.py update <issue_number> --status doing
   python3 scripts/github_tasks.py update <issue_number> --status done --comment "Short summary of changes and test results."
   ```

## Gotchas

- Never print, log, or echo `GITHUB_TOKEN`, `GH_TOKEN`, or raw contents of `.env` / `agent.env` to stdout or chat responses.
- Keep `status:*` labels mutually exclusive by using the `update --status` command instead of manually adding a second status label.
