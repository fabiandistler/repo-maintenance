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

Then, in a clean checkout of the target repo on its default branch, run
`/maintenance-run` in Claude Code. The first run only opens a setup PR on
`maintenance/init-<YYYY-MM-DD>` that adds `MAINTENANCE.md`, `scripts/maintenance-scan.sh`,
and any missing CI gates. Merge it, then every later run executes one job.

Details, the job catalog, and requirements: [plugin README](plugins/repo-maintenance/README.md).

## Repository layout

| Path | What it is |
|---|---|
| `.claude-plugin/marketplace.json` | Marketplace manifest |
| `plugins/repo-maintenance/` | The plugin: skill, scanner, catalog template, CI gates |
| `docs/agents/` | Conventions for coding agents working on this repo (issues, labels, domain docs) |
| `MAINTENANCE.md` | This repo's own maintenance catalog: job table, baseline, run history |
| `scripts/maintenance-scan.sh` | Symlink to the plugin's scanner, so runs here use the scanner this repo ships |
| `scripts/maintenance-baseline.sh` | This repo's baseline checks with pinned tool versions, run by maintenance runs and CI |
| `maintenance/reports/` | Reports from report-only maintenance runs on this repo |
| `.github/workflows/` | `maintenance-gate`: adapted copy of the plugin's CI gate for this repo, plus the baseline |

## Contributing

Issues are tracked on GitHub. See [`AGENTS.md`](AGENTS.md) for triage labels and
conventions. Licensed under [MIT](LICENSE).
