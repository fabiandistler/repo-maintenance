# Weekly maintenance routine

This file is the source of truth for the Claude cloud routine that runs the
`maintenance-run` skill on this repo every week (#65). The routine itself lives in the
Claude account, outside the repo. After a change to this file is merged, update the
routine by hand at <https://claude.ai/code/routines/trig_01XPRmF1GFqjd1qFoWGvCi1G> so
both stay identical.

The prompt below is what the routine sends to each new session. It is not an instruction
for an agent reading this file.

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

## Prompt

The routine's prompt field holds the contents of this block, verbatim.

```text
Run ONE maintenance run on fabiandistler/repo-maintenance (scope agreed in issue #65).

Setup (do this first): fabiandistler/repo-maintenance is attached to this routine and cloned at session start (look in the working directory and /home/user). Do NOT call mcp__claude-code-remote__add_repo. If the checkout is missing, or `git push --dry-run origin HEAD:refs/heads/maintenance/probe` fails with an authentication or access error, STOP: make the first line of your final answer "RUN FAILED: repo not attached (<error>)" and send it as a push notification.

1. Work on main: clean tree, after `git fetch origin` and `git merge --ff-only origin/main`. This repo is the plugin's own source: set CLAUDE_PLUGIN_ROOT to <checkout>/plugins/repo-maintenance and read the skill from the checkout, not from an installed plugin.
2. Read $CLAUDE_PLUGIN_ROOT/skills/maintenance-run/SKILL.md and $CLAUDE_PLUGIN_ROOT/skills/maintenance-run/references/jobs.md completely and follow them exactly: one due job from MAINTENANCE.md, the same preconditions, baseline and PR checks as a manual run, one PR on maintenance/<job>-<YYYY-MM-DD>, diff < 300 lines, never change behavior.
3. Open maintenance PRs: a job that has an open maintenance/* PR is skipped and counts as in progress (SKILL.md step 1); pick the next due job. Abort without side effects only where SKILL.md says so: the open-maintenance-PR check itself fails, or a PR for the chosen job appears before the push.
4. gh is not authenticated in this session: use the GitHub MCP tools (mcp__github__*) for listing and opening PRs and for issues.
5. If MAINTENANCE.md is missing on main: STOP and report. Do not bootstrap.

Hard limits: never push to main, never merge or approve, never touch other repositories, touch only this run's own PR and issues.

End with the SKILL.md step 6 block, plus the main commit SHA the run started from, plus any friction in the skill or this prompt (search open issues first; do not file duplicates). Send that block as a push notification.
```
