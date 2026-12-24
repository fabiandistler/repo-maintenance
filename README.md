# repo-maintenance

A Claude Code plugin marketplace with one plugin, `repo-maintenance`. It runs
maintenance on R and Python repos. Each run picks exactly one due job from a
`MAINTENANCE.md` catalog in the target repo and delivers the result as a report or a small
pull request.

It does not replace linters or security scanners. Anything a tool can decide on its own
belongs in CI, and the plugin ships a CI gate for it. The agent only handles the question
a tool leaves open, such as "will this dependency update break me?"

## Quick start

Install the plugin once with the Claude Code CLI:

```bash
claude plugin marketplace add fabiandistler/repo-maintenance
claude plugin install repo-maintenance@repo-maintenance
```

Then pick a mode. Each has its own quick start, with its requirements, in the plugin README:

| Mode | You run | You get | Quick start |
|---|---|---|---|
| Maintenance runs | `/maintenance-run` | a setup PR on the first run, then one due job per run as a small PR | [Maintenance runs](plugins/repo-maintenance/README.md#maintenance-runs) |
| Ad-hoc jobs | `/ad-hoc-job` | choose catalog jobs and see their findings in the chat | [Ad-hoc jobs](plugins/repo-maintenance/README.md#ad-hoc-jobs) |
| Git hooks only | `/prek-hooks` | a pinned `.pre-commit-config.yaml` with gitleaks and the repo's formatters and linters | [Git hooks only](plugins/repo-maintenance/README.md#git-hooks-only) |

The job catalog, how a job is chosen, and the CI gates are in the
[plugin README](plugins/repo-maintenance/README.md).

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

## How this repo maintains itself

This repo runs its own plugin on itself, and the notes behind that live in `docs/agents/`.
They are maintainer documentation; you do not need them to use the plugin.

- [`MAINTENANCE.md`](MAINTENANCE.md): this repo's own job catalog and baseline.
- [`docs/agents/weekly-maintenance-routine.md`](docs/agents/weekly-maintenance-routine.md):
  the scheduled run that executes one due job from `MAINTENANCE.md` each week and opens its PR
  on `maintenance/<job>-<YYYY-MM-DD>`. It never merges. A PR that only adds a report merges
  itself after a passed automated review and green checks
  ([`report-auto-merge.yml`](.github/workflows/report-auto-merge.yml)); every other one waits
  for the maintainer.
- [`docs/agents/target-repo-maintenance-routine.md`](docs/agents/target-repo-maintenance-routine.md):
  the shared prompt of the routines that maintain other repos.
- [`docs/agents/issue-tracker.md`](docs/agents/issue-tracker.md) and
  [`docs/agents/triage-labels.md`](docs/agents/triage-labels.md): how issues are tracked and
  triaged, and what each label starts.
- [`docs/agents/domain.md`](docs/agents/domain.md) and [`GLOSSARY.md`](GLOSSARY.md): the
  vocabulary of the plugin (job, catalog, run record, ...) and of the repo's own machinery.
- [`AGENTS.md`](AGENTS.md): the entry point for coding agents working on this repo.

The plugin declares no `version` in `plugin.json` or in the marketplace entry, on purpose:
a pinned version that is not bumped keeps every user on their cached copy.
`tests/test_plugin_manifests.py` fails if either gains one.

## Repository layout

| Path | What it is |
|---|---|
| `.claude-plugin/marketplace.json` | Marketplace manifest |
| `plugins/repo-maintenance/` | The plugin: skills, scanner, catalog template, CI gates |
| `docs/agents/` | Maintainer documentation, see above |
| `docs/evals/` | Hand-run content evals of the skills, such as [`maintenance-run`](docs/evals/maintenance-run/README.md) |
| `MAINTENANCE.md`, `maintenance/` | This repo's own catalog, run records and reports |
| `docs/maintenance-scanners.md` | What the scanners do not cover here and what each job means in this repo; a run reads it with `MAINTENANCE.md` |
| `scripts/` | The scanner, its sourced modules and the Bash and Python mutation backends (symlinks to the plugin's), and this repo's baseline checks |
| `tests/`, `test/` | Python unittests and the Bats suite; Bats is vendored as submodules under `test/bats/` |
| `.github/` | CI: the maintenance gate and baseline, automated reviews, the merge of report-only maintenance PRs, Dependabot, and the callers of the software factory in [fabiandistler/agents](https://github.com/fabiandistler/agents) |
| `instructions/` | Instruction files of the automated reviews |

## Contributing

Issues are tracked on GitHub. See [`AGENTS.md`](AGENTS.md) for triage labels and
conventions. Licensed under [MIT](LICENSE).

### Run the checks

CI runs the same checks on every pull request, so run them before you push. Once per clone,
check out the vendored Bats submodules and install the git hooks:

```bash
git submodule update --init
prek install
```

Then, from the repository root:

```bash
scripts/maintenance-baseline.sh
prek run --all-files
```

The baseline script prints one `PASS`/`FAIL` line per check and exits non-zero if one fails.
Which checks it runs, the tools it needs on `PATH`, and why it refuses jq older than 1.7 are
in [`MAINTENANCE.md` *Baseline*](MAINTENANCE.md#baseline).
