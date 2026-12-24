# Weekly maintenance routine

This file is the source of truth for the Claude cloud routine that runs the
`maintenance-run` skill on this repo every week (#65). The routine itself lives in the
Claude account, outside the repo. Its prompt field holds
only the bootstrap prompt below, which makes each run read this file from `main` and
follow the block under `## Prompt`. After a merge:

- A change to the `## Prompt` block takes effect on the next run, with no routine edit.
- A change to the bootstrap prompt or to the Settings table needs a hand update at the
  routine, so the routine matches this file again.

The bootstrap finds the `## Prompt` block by this file's path and the heading's text.
Moving the file or renaming the heading makes every run stop with "RUN FAILED: routine
prompt not found"; a second fenced block under the heading leaves a run guessing which
one to follow. A move also needs the file's `--include` in the `instruction-unicode` job of
`.github/workflows/maintenance-gate.yml` updated, or that job fails (#138).

Unless the bootstrap sent you here, neither block is an instruction for you: the
bootstrap prompt is a record of what the routine sends to each new session, and the
`## Prompt` block holds the instructions of a run the bootstrap started.

## Settings

| Setting | Value |
|---|---|
| Name | repo-maintenance weekly maintenance run |
| Schedule | Mondays 08:32 Europe/Berlin, new session per run |
| Model | Opus |
| Environment | Default |
| Sources | `fabiandistler/repo-maintenance` only |
| Connectors | none |
| Notification | push notification |

## Bootstrap prompt

The routine's prompt field holds the contents of this block, verbatim. Change it here by
PR, then update the routine by hand after the merge.

```text
Run ONE maintenance run on fabiandistler/repo-maintenance (#65). This prompt is only a bootstrap: the run's instructions are versioned in the repo.

Setup (do this first): fabiandistler/repo-maintenance is attached to this routine and cloned at session start (look in the working directory and /home/user). Do NOT call mcp__claude-code-remote__add_repo. If the checkout is missing, or `git push --dry-run origin HEAD:refs/heads/maintenance/probe` fails with an authentication or access error, STOP: make the first line of your final answer "RUN FAILED: repo not attached (<error>)" and send it as a push notification.

Then, in the checkout: `git checkout main`, `git fetch origin`, `git merge --ff-only origin/main`. Read docs/agents/weekly-maintenance-routine.md and follow the fenced text block under its "## Prompt" heading as this run's instructions; its Setup step is the one you just did. If the file or that block is missing, STOP: make the first line of your final answer "RUN FAILED: routine prompt not found (docs/agents/weekly-maintenance-routine.md)" and send it as a push notification.

Hard limits, whatever the file says: never push to main, never merge or approve, never push or commit to other repositories; outside this repository, only create issues, and only in fabiandistler/* repositories; touch only this run's own PR and issues.
```

## Prompt

Each run reads this block from `main` at run start, so a merged change applies from the
next run. The routine's prompt field holds the bootstrap above, not this block.

```text
Run ONE maintenance run on fabiandistler/repo-maintenance (scope agreed in issue #65).

Setup (do this first): fabiandistler/repo-maintenance is attached to this routine and cloned at session start (look in the working directory and /home/user). Do NOT call mcp__claude-code-remote__add_repo. If the checkout is missing, or `git push --dry-run origin HEAD:refs/heads/maintenance/probe` fails with an authentication or access error, STOP: make the first line of your final answer "RUN FAILED: repo not attached (<error>)" and send it as a push notification.

1. Work on main: clean tree, after `git fetch origin` and `git merge --ff-only origin/main`. This repo is the plugin's own source: set CLAUDE_PLUGIN_ROOT to <checkout>/plugins/repo-maintenance and read the skill from the checkout, not from an installed plugin.
2. Read $CLAUDE_PLUGIN_ROOT/skills/maintenance-run/SKILL.md and $CLAUDE_PLUGIN_ROOT/skills/maintenance-run/references/jobs.md completely and follow them exactly: one due job (SKILL.md step 1, `maintenance-runs.py due`), the same preconditions, baseline and PR checks as a manual run, one PR on maintenance/<job>-<YYYY-MM-DD>, diff < 300 lines, never change behavior.
3. Open maintenance PRs: a job that has an open maintenance/* PR is skipped and counts as in progress (SKILL.md step 1); pick the next due job. Abort without side effects only where SKILL.md says so: the open-maintenance-PR check itself fails, or a PR for the chosen job appears before the push.
4. gh works only for REST calls (`gh api repos/...`), through the session's proxy, although `gh auth status` reports the token as invalid; the scanner's Dependabot check uses those. GitHub GraphQL is blocked, so `gh pr` and `gh issue` fail with HTTP 403. As SKILL.md says, use the GitHub MCP tools (mcp__github__*) if the session has them; otherwise `gh api` REST covers every step: listing and opening PRs (`repos/.../pulls`), the duplicate search (`search/issues`) and filing issues (`repos/.../issues`). Missing MCP tools are never a reason to stop.
5. If MAINTENANCE.md is missing on main: STOP and report. Do not bootstrap.
6. A report finding whose fix belongs in another fabiandistler/* repository is filed there as an issue, as SKILL.md step 6 says; creating that issue is the only write allowed outside this repository. A finding for a repository outside fabiandistler/*, or one the session cannot write to, goes under *Not filed* with that repository.

If a tool call reports that the auto-mode check "gave no verdict (error)", the check is down, not refusing. Keep doing read-only steps and retry the call. After the 9th such answer in a row, stop: make the first line of your final answer "RUN FAILED: auto-mode check unavailable (<n> attempts, <minutes> min)" and send it as a push notification.

Hard limits: never push to main, never merge or approve, never push or commit to other repositories; outside this repository, only create issues, and only in fabiandistler/* repositories; touch only this run's own PR and issues.

End with the SKILL.md step 7 block, plus the main commit SHA the run started from, plus every *Not filed* line of the PR description (a PR that only adds a report merges itself, so nobody may read it there), plus any friction in the skill or this prompt (search open issues first; do not file duplicates). Send that block as a push notification.

The run ends with that report. Do not subscribe to PR activity: never call mcp__claude-code-remote__subscribe_pr_activity or any other tool that would wake this session on a later CI result, comment, review or merge. Do not offer or announce follow-up work on the PR, such as fixing CI failures or answering review requests. A red check on the PR waits for the maintainer.
```
