---
name: github-issue-completion-comment
description: Automatically post a structured completion comment to the linked GitHub Issue whenever an agent creates, finishes, or completes a Pull Request (PR) / Merge Request (MR). Covers what was actually done, deviations from the original issue, scope changes during development, and the PR/MR link. Use immediately after opening or completing a PR/MR for a GitHub Issue, or when the user asks to wrap up a PR and report back to the issue.
---
# github-issue-completion-comment

Automatically post an honest, structured completion report as a comment on the linked GitHub Issue whenever you create or finish a Pull Request (PR) / Merge Request (MR), capturing what was actually implemented, any deviations from the original requirements, how the task evolved during development, and the PR/MR link.

## When to Use

- You just created, updated, or finished a Pull Request (PR) / Merge Request (MR) as the final step of implementing a GitHub Issue (e.g., `#7`, `#10`).
- The user asks you to open/finish a PR for an issue and automatically log the outcome in the issue comments.
- A branch implementation is ready in a PR and needs a summary comment + status update (`done`) on the corresponding GitHub Issue.

## Steps

1. Identify the linked GitHub Issue number from the branch name (e.g., `feat/10-...`), PR title/body (`Closes #10`), or conversation context, and obtain the PR/MR URL (`gh pr view --json url -q .url` or the PR creation output).
2. Gather verified facts before drafting the comment so the report reflects the actual PR rather than the initial plan:
   - Read the original issue description and `Definition of Done` using `python3 scripts/github_tasks.py view <issue_number>` (or `GET /repos/{owner}/{repo}/issues/<issue_number>` if the helper script is absent).
   - Inspect the actual PR changes (`git diff main...HEAD`, `git log -n 10 --oneline`, or `gh pr diff`) and test results.
3. Structure the comment cleanly (in the language of the issue/user request):

   ```markdown
   **Что фактически сделано:**
   - <concrete implemented changes, affected files, and verified checks/tests>

   **Отступления от исходной задачи:**
   - <specific differences from the original issue, skipped items, or workarounds; write "Без отступлений" if none>

   **Как изменилась задача в процессе разработки:**
   - <scope adjustments, newly discovered edge cases, or architectural decisions made along the way>

   **Merge Request:** <PR/MR URL>
   ```

4. Post the comment to the GitHub Issue (and update status to `done` if the PR completes the issue):
   - If `scripts/github_tasks.py` exists in the project root, run from the project root:

     ```bash
     python3 scripts/github_tasks.py update <issue_number> --status done --comment "<formatted_comment>"
     ```

     Omit `--status done` if the PR is still a draft or only partially addresses the issue.
   - If `scripts/github_tasks.py` is not present, send `POST /repos/{owner}/{repo}/issues/<issue_number>/comments` via GitHub REST API using `GITHUB_TOKEN` or `GH_TOKEN` from environment variables, `.env`, `agent.env`, or `~/.config/popolochkam-agent.env`.

5. Return the PR URL and the updated issue URL in your final response.

## Gotchas

- Never print, log, or echo `GITHUB_TOKEN`, `GH_TOKEN`, or raw contents of `.env` / `agent.env` to stdout or chat responses.
- Never fabricate deviations, test results, or PR/MR URLs. Always verify the actual PR diff and URL before commenting.
