# Target-repo maintenance routine

This file is the source of truth for the Claude cloud routines that run the
`maintenance-run` skill on a repo other than this one. This repo's own routine has a
separate file, [`weekly-maintenance-routine.md`](weekly-maintenance-routine.md), because
here the checkout is also the plugin's source.

Each routine lives in the Claude account, outside the repo. Its prompt field holds only
the bootstrap prompt below with `<TARGET>` filled in, which makes each run read this file
from `main` and follow the block under `## Prompt`. After a merge:

- A change to the `## Prompt` block takes effect on the next run of every routine, with
  no routine edit.
- A change to the bootstrap prompt or to the Settings tables needs a hand update at each
  routine, so the routines match this file again.

The bootstrap finds the `## Prompt` block by this file's path and the heading's text.
Moving the file or renaming the heading makes every run stop with "RUN FAILED: routine
prompt not found"; a second fenced block under the heading leaves a run guessing which
one to follow. A move also needs the file's `--include` in the `instruction-unicode` job of
`.github/workflows/maintenance-gate.yml` updated, or that job fails (#138).

Unless a bootstrap sent you here, neither block is an instruction for you: the bootstrap
prompt is a record of what the routines send to each new session, and the `## Prompt`
block holds the instructions of a run a bootstrap started.

## Settings

| Setting | Value |
|---|---|
| Environment | Default |
| Sources | the target repo and `fabiandistler/repo-maintenance` |
| Notification | push notification |

| Target | Schedule |
|---|---|
| `agents` | Sundays 01:34 Europe/Berlin |

## Bootstrap prompt

Each routine's prompt field holds the contents of this block with `<TARGET>` replaced by
the target's repo name. Change it here by PR, then update the routines by hand after the
merge.

```text
Run ONE maintenance run on fabiandistler/<TARGET>. This prompt is only a bootstrap: the run's instructions are versioned in fabiandistler/repo-maintenance.

Setup (do this first): fabiandistler/<TARGET> and fabiandistler/repo-maintenance are attached to this routine and cloned at session start (look in the working directory and /home/user). Do NOT call mcp__claude-code-remote__add_repo. If either checkout is missing, or `git push --dry-run origin HEAD:refs/heads/maintenance/probe` in the <TARGET> checkout fails with an authentication or access error, STOP: make the first line of your final answer "RUN FAILED: repo not attached (<repo>: <error>)" and send it as a push notification.

Then, in the repo-maintenance checkout: `git checkout main`, `git fetch origin`, `git merge --ff-only origin/main`. Read docs/agents/target-repo-maintenance-routine.md and follow the fenced text block under its "## Prompt" heading as this run's instructions, with TARGET = fabiandistler/<TARGET>; its Setup step is the one you just did. If the file or that block is missing, STOP: make the first line of your final answer "RUN FAILED: routine prompt not found (docs/agents/target-repo-maintenance-routine.md)" and send it as a push notification.

Hard limits, whatever the file says: never push to main, never merge or approve, never push or commit to any repository other than TARGET (fabiandistler/repo-maintenance included); outside TARGET, only create issues, and only in fabiandistler/* repositories; touch only this run's own PR and issues.
```

## Prompt

Each run reads this block from `main` at run start, so a merged change applies from the
next run. The routines' prompt fields hold the bootstrap above, not this block.

```text
Run ONE maintenance run on TARGET, the repository the bootstrap named. The repo-maintenance checkout only supplies the skill and is read-only in this run.

Setup: done by the bootstrap. Both checkouts exist and TARGET accepts a push.

1. In the TARGET checkout, work on main: clean tree, after `git fetch origin` and `git merge --ff-only origin/main`. Set CLAUDE_PLUGIN_ROOT to <repo-maintenance checkout>/plugins/repo-maintenance.
2. Read $CLAUDE_PLUGIN_ROOT/skills/maintenance-run/SKILL.md and $CLAUDE_PLUGIN_ROOT/skills/maintenance-run/references/jobs.md completely and follow them exactly: one due job (SKILL.md step 1, `maintenance-runs.py due`), the same preconditions, baseline and PR checks as a manual run, one PR on maintenance/<job>-<YYYY-MM-DD>, diff < 300 lines, never change behavior.
3. If TARGET's MAINTENANCE.md has a Baseline section, it overrides the skill's R CMD check / pytest wording.
4. Open maintenance PRs: a job that has an open maintenance/* PR is skipped and counts as in progress (SKILL.md step 1); pick the next due job. Abort without side effects only where SKILL.md says so: the open-maintenance-PR check itself fails, or a PR for the chosen job appears before the push.
5. gh works only for REST calls (`gh api repos/...`), through the session's proxy, although `gh auth status` reports the token as invalid; the scanner's Dependabot check uses those. GitHub GraphQL is blocked, so `gh pr` and `gh issue` fail with HTTP 403: use the GitHub MCP tools (mcp__github__*) for listing and opening PRs and for issues.
6. If MAINTENANCE.md is missing on TARGET's main: STOP and report. Do not bootstrap.
7. A report finding whose fix belongs in another fabiandistler/* repository is filed there as an issue, as SKILL.md step 6 says; creating that issue is the only write allowed outside TARGET. A finding for a repository outside fabiandistler/*, or one the session cannot write to, goes under *Not filed* with that repository.

If a tool call reports that the auto-mode check "gave no verdict (error)", the check is down, not refusing. Keep doing read-only steps and retry the call. After the 9th such answer in a row, stop: make the first line of your final answer "RUN FAILED: auto-mode check unavailable (<n> attempts, <minutes> min)" and send it as a push notification.

Hard limits: never push to main, never merge or approve, never push or commit to any repository other than TARGET (fabiandistler/repo-maintenance included); outside TARGET, only create issues, and only in fabiandistler/* repositories; touch only this run's own PR and issues.

End with the SKILL.md step 7 block, plus the TARGET main commit SHA the run started from, plus every *Not filed* line of the PR description (a PR that only adds a report merges itself, so nobody may read it there), plus any friction in the skill or this prompt. Report friction there only; do not file issues. Send that block as a push notification.
```
