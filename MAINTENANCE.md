# MAINTENANCE - maintenance catalog

<!--
Source: prompt idea by Fabian Distler, 2026-09-01, developed with skill `idee-zu-artefakt`.
Run by: plugin `repo-maintenance`, skill `maintenance-run`.
Review date: 2026-12-01 - see sunset condition below.
Adapted catalog: this is the plugin's own repo, so it maintains itself with its own tooling.
-->

## Rules

1. **Exactly one job per run.**
2. **Job choice by relative overdueness:** `score = (today - last_run) / cooldown`.
   Highest score wins, a job never run counts as infinite, ties go to catalog order.
   Reason: picking by absolute date, a 7-day job would take every slot.
   `last_run` is the date of the job's newest record under *Runs* below.
   A job whose cooldown is `off` is retired: it is never due, and the asset-drift job
   does not propose it again. Retire a job instead of deleting its row.
3. **A job with an open maintenance PR is skipped** and counts as in progress.
4. **Every run ends in exactly one PR** on `maintenance/<job>-<YYYY-MM-DD>`, report-only jobs
   too. No commit to the default branch. A PR that only adds a report and its run record merges
   itself once its review passed and every other check is green
   (`.github/workflows/report-auto-merge.yml`); every other PR waits for the maintainer.
5. **Diff budget < 300 lines.** The rest goes under *Backlog*.
6. **The repo's own behavior is never changed.** Changes only to docs, dead exports, test
   infrastructure, and the plugin-owned copies listed in `maintenance/assets.lock` - and only
   with identical check status before and after the run.

## What does NOT belong in this catalog

Anything a tool answers conclusively belongs in the CI gate, not in an agent run. A job that
regularly finds nothing when CI is green only burns rotation slots: retire it with the
cooldown `off` (rule 2).

| Once planned as a job | Runs in CI instead |
|---|---|
| security-footguns (secrets) | `maintenance-gate` -> gitleaks |
| workflow security of the shipped gates and this repo's own workflows | baseline below -> zizmor over `assets/ci/`, `.github/workflows/` and `.github/dependabot.yml` |
| invisible characters in instruction files | `maintenance-gate` -> `instruction-unicode`: the shipped `maintenance-instruction-unicode.py`, with `--include` for the two routine prompts under `docs/agents/` and the plugin's `agents/job-runner.md` |
| formatting, types, file size | `maintenance-gate` -> `hooks`: `prek run --all-files` with the hooks of `.pre-commit-config.yaml` |
| broken report references in run records | `maintenance-gate` -> `baseline`: `maintenance-runs.py check-reports` |
| pin bumps in `.github/workflows/` | Dependabot (`.github/dependabot.yml`, 7-day cooldown, none for the factory callers' agents pins). It does not read `assets/ci/`; those pins stay with `deps-audit` |

## Preconditions per run

- Clean working tree. The run switches a clean checkout to the default branch and
  fast-forwards it itself; a dirty tree stops the run.
- Baseline recorded **before** the run - see *Baseline* below. This repo is neither an R
  package nor a Python package, so `R CMD check` and `pytest` do not apply as written.
- Red or missing baseline -> report jobs only.

## Baseline

Captured before the run and reproduced identically afterwards:

```bash
scripts/maintenance-baseline.sh
```

Eight checks: ruff, shellcheck on the scanner, `py_compile` on `maintenance-new-deps.py`,
`maintenance-r-advisories.py`, `maintenance-assets.py`, `maintenance-runs.py` and their `maintenance_assets/` package,
`maintenance-instruction-unicode.py`, `maintenance-python-eol.py`, `maintenance-mutation-python`, `maintenance_mutation_suite.py` and `maintenance_mutation_hook.py`,
zizmor on the shipped gates and on this repo's own workflows and Dependabot config,
actionlint on the shipped gates and this repo's own workflows, the two manifests as JSON, the unittests `tests/test_python_eol.py`,
`tests/test_plugin_manifests.py`, `tests/test_gate_*.py`, `tests/test_r_advisories.py`,
`tests/test_new_deps.py`, `tests/test_instruction_unicode.py`, `tests/test_review_workflow.py`, `tests/test_report_auto_merge.py`, `tests/test_self_merge_paths.py`, `tests/test_factory_*.py`, `tests/test_assets_*.py`, `tests/test_mutation_python*.py`, `tests/test_runs_*.py`, `tests/test_scan_*.py`, `tests/test_docs_*.py`, `tests/test_eval_*.py` and `tests/test_prek_hooks_pins.py` (with the script's pinned pytest, which `tests/test_mutation_python_pytest.py` needs), and the Bats suite `bats test/` (vendored submodules under `test/bats/`; run
`git submodule update --init` once after cloning). The script pins every tool version, so a
tool release cannot turn the baseline red without a code change. Each pinned package is exempt from a
uv cooldown (`exclude-newer`) in the user's `uv.toml`, so a pin younger than the cooldown still
resolves. ruff and shellcheck take their
version from the hook revs in `.pre-commit-config.yaml`, so hook and baseline run the same release. The `baseline` job in
`maintenance-gate` runs the same script on every PR. The script needs uv, uvx, git, python3 >= 3.11 and jq >= 1.7 on
`PATH` and exits 3 otherwise: the tests run jq, and jq 1.6 (RHEL 9) differs from the 1.7 on the CI runners in edge
cases such as `jq -e` on empty input, so a local baseline could disagree with CI about the same commit. Record `N/8 passed` (the summary line
without its `baseline:` prefix) as the `baseline` of the run record.
`zizmor --offline` because online audits need a GitHub token.

`scripts/maintenance-scan.sh` is a symlink to `plugins/repo-maintenance/assets/maintenance-scan.sh`,
so the scanner the runs use is always the one this repo ships.

A run here must never change the plugin's behavior (`SKILL.md` procedure, scanner logic,
gate contents): those are product changes for a normal PR, not maintenance.

## Jobs

| # | Job | Scanner | Output | Cooldown |
|---|---|---|---|---|
| 1 | `deps-audit` | yes | Report | 7d |
| 2 | `doc-drift` | no | PR | 14d |
| 3 | `dead-exports` | yes | PR | off |
| 4 | `error-edges` | no | Report | 14d |
| 5 | `test-flakiness` | yes | PR | off |
| 6 | `perf-quickwins` | no | Report | off |
| 7 | `semantic-duplication` | no | Report | off |
| 8 | `asset-drift` | yes | PR or report | 30d |
| 9 | `mutation-survivors` | yes | Report | 30d |
| 10 | `hotspots` | no | Report | 60d |
| 11 | `agent-doc-drift` | no | PR | 14d |

Open question per job (details in the skill under `references/jobs.md`):

1. **deps-audit** - Will these updates break me, and does this advisory hit code we call?
   The scanner or the weekly CI report delivers the list, the run delivers breaking-change
   risk from changelogs it has read, and a decision per finding.
2. **doc-drift** - Do the docs still describe what the code does? Proven by running the
   examples. Only docs are touched.
3. **dead-exports** - Is this export really dead across the package boundary? Evidence per
   removal: git grep, NAMESPACE/`__all__`, vignettes, reverse deps, `git log -S`.
4. **error-edges** - Where does the code swallow an error someone should see? Report, no
   PR.
5. **test-flakiness** - Is this time, randomness, or network dependency in the test
   intentional? Only the source of nondeterminism is replaced, never the assertion.
6. **perf-quickwins** - Is this measurably slow, or does it just look ugly? No measurement,
   no finding.
7. **semantic-duplication** - Does this logic already exist elsewhere in a different shape?
   Also parameters no caller passes, single-implementation abstractions, pure wrappers.
   Evidence: both locations and a shared input with the same output. Report, no PR.
8. **asset-drift** - Is the adapted copy a change to keep, or drift to resolve? The scanner
   compares each copy with `maintenance/assets.lock` and the installed plugin; only copies
   unchanged since their lock row are updated, adapted ones are reported with their diff.
9. **mutation-survivors** - Is this survivor a real test gap or an equivalent mutant?
   The scanner mutates Backlog files, changed sources and the sources of changed tests, up
   to 300 mutants a run, and lists only survivors of the full suite. Report, no PR: the run
   writes no tests.
10. **hotspots** - Of the files that change most often, which are worth refactoring and
   which are just busy but healthy? Git churn since the last run and a complexity measure
   rank the candidates; the run reads the top ones and gives each a verdict, refactor or
   leave, with its commit count and locations. Report, no PR: a refactor goes through an issue.
11. **agent-doc-drift** - Do the claims in the agent-facing docs still hold? `AGENTS.md`
   or `CLAUDE.md`, `GLOSSARY.md`, the ADRs and `docs/agents/`, each claim proven by one
   command: the path exists, the command runs, the named job, workflow or label exists,
   the ADR's status matches the code. Only these docs are touched.

## Retired jobs

`dead-exports`, `test-flakiness`, `perf-quickwins` and `semantic-duplication` are retired
(cooldown `off`, #147): across the recorded runs of this repo and two others they took 39%
of the runs, and their only job-relevant output was one `.pyc` removal. Their rows and open
questions stay so `asset-drift` does not append them again; set a cooldown to bring one back.

## Notes on the scanners in this repository

Read [`docs/maintenance-scanners.md`](docs/maintenance-scanners.md) before each run: it says
which scanners cover nothing here and what each job means in this repository.

## Backlog

- mutation-survivors: plugins/repo-maintenance/assets/maintenance-runs.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance_assets/runs.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance_mutation_suite.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance_assets/__init__.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance-instruction-unicode.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance-new-deps.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance-python-eol.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance-r-advisories.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance_assets/catalog.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance_assets/errors.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance_assets/lock.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance_assets/migrate.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance_assets/pins.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance_assets/safe_write.py
- mutation-survivors: plugins/repo-maintenance/assets/maintenance_assets/hook_fragments.py
- mutation-survivors: scripts/maintenance-baseline.sh
- mutation-survivors: plugins/repo-maintenance/assets/maintenance-scan.sh
- mutation-survivors: plugins/repo-maintenance/assets/maintenance-scan-mutation.sh
- mutation-survivors: plugins/repo-maintenance/skills/maintenance-run/references/setup-dependabot.sh
- mutation-survivors: plugins/repo-maintenance/skills/prek-hooks/references/check-file-tokens.sh
- mutation-survivors: plugins/repo-maintenance/skills/prek-hooks/references/setup-hooks.sh
- mutation-survivors: scripts/hooks/check-file-tokens.sh
- mutation-survivors: plugins/repo-maintenance/skills/maintenance-run/references/fix-artipacked.sh
- mutation-survivors: plugins/repo-maintenance/skills/maintenance-run/references/sync-default-branch.sh
- mutation-survivors: plugins/repo-maintenance/assets/maintenance-scan-update-automation.sh
- mutation-survivors: plugins/repo-maintenance/assets/maintenance-mutation-r.R

## Runs

Every run adds one record, `maintenance/runs/<YYYY-MM-DD>-<job>.md` (date, job, output,
baseline, PR branch, report), and edits nothing else that runs share except *Backlog*: work
the diff budget left (rule 5), and the bullets `mutation-survivors` rewrites on every run. So
open maintenance PRs can conflict only in *Backlog*. Last run, score and the next due job are
derived from these records by
`python3 plugins/repo-maintenance/assets/maintenance-runs.py due`; this file holds only the
catalog. Only merged runs count: a record reaches `main` with its PR. The records up to
2026-11-06 were migrated from the former run history (#90); their `baseline` is `-`.

## Sunset condition

Review date 2026-12-01, then at every later review. A job's yield is counted per run: issues
filed from its report that a merged PR closed, plus its merged change PRs. A job whose last
three runs (all its runs, if it has fewer) yielded nothing is retired with the cooldown `off`.
The run records name each run's report and PR branch, so no extra tooling is needed. If every
job is retired, replace the plugin with a manual checklist and uninstall it.

## Sunset review on 2026-12-01

Keep all four active jobs. Each produced a merged fix or documentation change in its
review window. The table covers the three latest [run records](maintenance/runs/) per active
job, or every record for a job with fewer runs. Issue numbers identify findings from the
reports. The linked PRs closed those issues or made the documentation change directly.

| Job | Run date | Qualifying outcomes |
|---|---|---|
| `deps-audit` | 2026-10-25 | Issues #69 and #70 closed by [PR #75](https://github.com/fabiandistler/repo-maintenance/pull/75) |
| | 2026-11-06 | Issues #115–117 closed by [PR #121](https://github.com/fabiandistler/repo-maintenance/pull/121) |
| | 2026-11-21 | Issue #177 closed by [PR #179](https://github.com/fabiandistler/repo-maintenance/pull/179) and #178 by [PR #180](https://github.com/fabiandistler/repo-maintenance/pull/180) |
| `doc-drift` | 2026-10-08 | Documentation updated in [PR #20](https://github.com/fabiandistler/repo-maintenance/pull/20) |
| | 2026-10-31 | Documentation updated in [PR #84](https://github.com/fabiandistler/repo-maintenance/pull/84) |
| | 2026-11-23 | Documentation updated in [PR #181](https://github.com/fabiandistler/repo-maintenance/pull/181) |
| `error-edges` | 2026-10-18 | Issue #35 closed by [PR #36](https://github.com/fabiandistler/repo-maintenance/pull/36) and #37 by [PR #38](https://github.com/fabiandistler/repo-maintenance/pull/38) |
| | 2026-11-07 | Issues #123–125 closed by [PR #128](https://github.com/fabiandistler/repo-maintenance/pull/128) |
| | 2026-11-30 | Issue #222 closed by [PR #225](https://github.com/fabiandistler/repo-maintenance/pull/225) and #223 by [PR #224](https://github.com/fabiandistler/repo-maintenance/pull/224) |
| `asset-drift` | 2026-11-02 | Issue #110 closed by [PR #111](https://github.com/fabiandistler/repo-maintenance/pull/111) |
