# repo-maintenance

A private Claude Code plugin marketplace with one plugin, `repo-maintenance`. It runs
maintenance on R and Python repos. Each run picks exactly one due job from a
`MAINTENANCE.md` catalog in the target repo and delivers the result as a report or a small
pull request.

It does not replace linters or security scanners. Anything a tool can decide on its own
belongs in CI, and the plugin ships a CI gate for it. The agent only handles the question
a tool leaves open, such as "will this dependency update break me?"

## Quick start

Requires the Claude Code CLI, plus `git` and either the GitHub MCP tools or an authenticated
`gh` for the target repo.

```bash
claude plugin marketplace add fabiandistler/repo-maintenance
claude plugin install repo-maintenance@repo-maintenance
```

Then, in a clean checkout of the target repo, run `/maintenance-run` in Claude Code; it
switches to the default branch itself. The first run only opens a setup PR on
`maintenance/init-<YYYY-MM-DD>` that adds `MAINTENANCE.md`, `scripts/maintenance-scan.sh`,
any missing CI gates, and `maintenance/assets.lock`, which records what was copied. Merge
it, then every later run executes one job.

Details, the job catalog, and requirements: [plugin README](plugins/repo-maintenance/README.md).

### Updates

The plugin declares no `version`, so Claude Code versions an installed copy by the commit
it came from, and every push to `main` reaches users at their next update. Background
auto-update is off by default for marketplaces outside Anthropic's own. Either:

- turn it on once: `/plugin` -> **Marketplaces** -> `repo-maintenance` -> **Enable auto-update**, or
- update by hand: `claude plugin update repo-maintenance@repo-maintenance` in the shell, or
  `/plugin marketplace update repo-maintenance` in a session.

A running session keeps the copy it loaded; run `/reload-plugins` or restart to apply.

A plugin update does not change the files the bootstrap copied into a target repo. The
`asset-drift` job does: it updates copies that are unchanged since the copy (action pins
aside, which stay with the repo's Dependabot), reports the ones the repo adapted with their
diff, and appends catalog jobs the repo's `MAINTENANCE.md` is missing.

The repository is private, and Claude Code runs `git` without prompts, so a background update
needs a credential that works unattended: over HTTPS a stored one (`gh auth login`, then
`gh auth setup-git`), over SSH a key loaded in `ssh-agent` with `github.com` in `known_hosts`.
Without one, the update fails quietly and the installed copy stays as it is.

Do not add `version` to `plugin.json` or to the marketplace entry: a pinned version that is
not bumped keeps every user on their cached copy. `tests/test_plugin_manifests.py` fails if
either gains one.

## Weekly maintenance run

This repo maintains itself with its own plugin. A Claude cloud routine runs
`maintenance-run` on it every Monday at 08:32 Europe/Berlin, in a new session per run.
Each run executes one due job from [`MAINTENANCE.md`](MAINTENANCE.md) and opens its PR on
`maintenance/<job>-<YYYY-MM-DD>`, or reports why it stopped. It never merges; review and
merge stay manual.

The routine lives in the Claude account, not in the repo. Manage it at
[its routine page](https://claude.ai/code/routines/trig_01XPRmF1GFqjd1qFoWGvCi1G); the
toggle there pauses and resumes it. Its prompts and settings are versioned in
[`docs/agents/weekly-maintenance-routine.md`](docs/agents/weekly-maintenance-routine.md)
and change there by PR. The routine holds only a bootstrap prompt that makes each run
follow the `## Prompt` block of that file on `main`, so a merged change to that block
applies from the next run. Only a change to the bootstrap or to the settings needs a hand
update on the routine page after the merge.

Routines that maintain other repos use the same pattern with one shared prompt, versioned
in
[`docs/agents/target-repo-maintenance-routine.md`](docs/agents/target-repo-maintenance-routine.md).

## Repository layout

| Path | What it is |
|---|---|
| `.claude-plugin/marketplace.json` | Marketplace manifest |
| `plugins/repo-maintenance/` | The plugin: skill, scanner, catalog template, CI gates |
| `docs/agents/` | Conventions for coding agents working on this repo (issues, labels, domain docs), plus the weekly maintenance routine's prompt |
| `MAINTENANCE.md` | This repo's own maintenance catalog: job table and baseline |
| `scripts/maintenance-scan.sh` | Symlink to the plugin's scanner, so runs here use the scanner this repo ships |
| `scripts/maintenance-baseline.sh` | This repo's baseline checks with pinned tool versions, run by maintenance runs and CI |
| `maintenance/runs/` | One record per maintenance run on this repo; the job choice is derived from them |
| `maintenance/reports/` | Reports from report-only maintenance runs on this repo |
| `tests/` | Python unittests for the shipped scripts, gate template and manifests, part of the baseline |
| `test/` | Bats suite for the shell scripts, part of the baseline; Bats itself vendored as submodules under `test/bats/` |
| `ruff.toml` | Ruff config for the baseline, independent of user-level settings |
| `.github/dependabot.yml` | Weekly bumps of the SHA-pinned actions in `.github/workflows/`, 7-day cooldown |
| `.github/workflows/` | `maintenance-gate`: adapted copy of the plugin's CI gate for this repo, plus the baseline; `maintenance-pr-review`: one automated review per maintenance PR; `triage-label`, `issue-triage`, `pr-review`, `implementer`, `implementer-queue`, `rework`, `fix-task`, `retro`, `pr-issue-links`, `hand-part-follow-up`: thin callers of the software factory in [fabiandistler/agents](https://github.com/fabiandistler/agents), pinned to one commit (#153); `pr-review` reviews every PR but the maintenance ones |
| `instructions/` | Instruction files of the automated reviews, read from the default branch: the maintenance review's prompt and the review standards both reviews use |

## Contributing

Issues are tracked on GitHub. See [`AGENTS.md`](AGENTS.md) for triage labels and
conventions. Licensed under [MIT](LICENSE).
