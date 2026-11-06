# MAINTENANCE - maintenance catalog

<!--
Source: prompt idea by Fabian Distler, 2026-09-01, developed with skill `idee-zu-artefakt`.
Run by: plugin `repo-maintenance`, skill `maintenance-run`.
Review date: 2026-12-01 - see sunset condition below.
Adapted catalog: this is the plugin's own repo, so it maintains itself with its own tooling.
-->

## Status

| Field | Value |
|---|---|
| Last run | 2026-11-06 |
| Last job | `deps-audit` (PR pending merge) |
| Next due job | `error-edges` (last run 2026-10-18, 14d cooldown, due since 2026-11-01) |
| Baseline status | green, 2026-11-06, 8/8, `scripts/maintenance-baseline.sh` (pinned, #33) |
| Open maintenance PRs | see open PRs with head `maintenance/` |

## Rules

1. **Exactly one job per run.**
2. **Job choice by relative overdueness:** `score = (today - last_run) / cooldown`.
   Highest score wins, `-` counts as infinite, ties go to catalog order.
   Reason: picking by absolute date, a 7-day job would take every slot.
3. **A job with an open maintenance PR is skipped** and counts as in progress.
4. **Every run ends in exactly one PR** on `maintenance/<job>-<YYYY-MM-DD>`, report-only jobs
   too. No commit to the default branch.
5. **Diff budget < 300 lines.** The rest goes under *Backlog*.
6. **The repo's own behavior is never changed.** Changes only to docs, dead exports, test
   infrastructure, and the plugin-owned copies listed in `maintenance/assets.lock` - and only
   with identical check status before and after the run.

## What does NOT belong in this catalog

Anything a tool answers conclusively belongs in the CI gate, not in an agent run. A job that
regularly finds nothing when CI is green only burns rotation slots.

| Once planned as a job | Runs in CI instead |
|---|---|
| security-footguns (secrets) | `maintenance-gate` -> gitleaks |
| workflow security of the shipped gates and this repo's own workflow | baseline below -> zizmor over `assets/ci/`, `.github/workflows/` and `.github/dependabot.yml` |
| formatting, types, file size | `maintenance-gate` -> `hooks`: `prek run --all-files` with the hooks of `.pre-commit-config.yaml` |
| pin bumps in `.github/workflows/` | Dependabot (`.github/dependabot.yml`, 7-day cooldown). It does not read `assets/ci/`; those pins stay with `deps-audit` |

## Preconditions per run

- Clean working tree, on the default branch, `git fetch` has run.
- Baseline recorded **before** the run - see *Baseline* below. This repo is neither an R
  package nor a Python package, so `R CMD check` and `pytest` do not apply as written.
- Red or missing baseline -> report jobs only.

## Baseline

Captured before the run and reproduced identically afterwards:

```bash
scripts/maintenance-baseline.sh
```

Eight checks: ruff, shellcheck on the scanner, `py_compile` on `maintenance-new-deps.py`,
`maintenance-r-advisories.py`, `maintenance-assets.py` and its `maintenance_assets/` package,
zizmor on the shipped gates and on this repo's own workflow and Dependabot config,
actionlint on the shipped gates, the two manifests as JSON, the unittests `tests/test_python_eol.py`,
`tests/test_plugin_manifests.py`, `tests/test_gate_template.py`, `tests/test_r_advisories.py`,
`tests/test_new_deps.py` and `tests/test_assets_*.py`, and the Bats suite `bats test/` (vendored submodules under `test/bats/`; run
`git submodule update --init` once after cloning). The script pins every tool version, so a
tool release cannot turn the baseline red without a code change. ruff and shellcheck take their
version from the hook revs in `.pre-commit-config.yaml`, so hook and baseline run the same release. The `baseline` job in
`maintenance-gate` runs the same script on every PR. Record the summary line
(`baseline: N/8 passed`) in the status block.
`zizmor --offline` because online audits need a GitHub token.

`scripts/maintenance-scan.sh` is a symlink to `plugins/repo-maintenance/assets/maintenance-scan.sh`,
so the scanner the runs use is always the one this repo ships.

A run here must never change the plugin's behavior (`SKILL.md` procedure, scanner logic,
gate contents): those are product changes for a normal PR, not maintenance.

## Jobs

| # | Job | Scanner | Output | Cooldown | Last run |
|---|---|---|---|---|---|
| 1 | `deps-audit` | yes | Report | 7d | 2026-11-06 |
| 2 | `doc-drift` | no | PR | 14d | 2026-10-31 |
| 3 | `dead-exports` | yes | PR | 14d | 2026-10-31 |
| 4 | `error-edges` | no | Report | 14d | 2026-10-18 |
| 5 | `test-flakiness` | yes | PR | 30d | 2026-10-20 |
| 6 | `perf-quickwins` | no | Report | 30d | 2026-10-28 |
| 7 | `semantic-duplication` | no | Report | 30d | 2026-10-30 |
| 8 | `asset-drift` | yes | PR or report | 30d | 2026-11-02 |

Open question per job (details in the skill under `references/jobs.md`):

1. **deps-audit** - Will these updates break me, and does this advisory hit code we call?
   The scanner or the weekly CI report delivers the list, the run delivers breaking-change
   risk from changelogs it has read, and a decision per finding.
2. **doc-drift** - Do the docs still describe what the code does? Proven by running the
   examples. Only docs are touched.
3. **dead-exports** - Is this export really dead across the package boundary? Evidence per
   removal: git grep, NAMESPACE/`__all__`, vignettes, reverse deps, `git log -S`.
4. **error-edges** - Where does the code swallow an error silently? Report, no PR.
5. **test-flakiness** - Is the time, randomness, or network dependency intentional? Only the
   source of nondeterminism is replaced, never the assertion.
6. **perf-quickwins** - Measurably slow, or just ugly? No measurement, no finding.
7. **semantic-duplication** - Does this logic already exist elsewhere in a different shape?
   Also parameters no caller passes, single-implementation abstractions, pure wrappers.
   Evidence: both locations and a shared input with the same output. Report, no PR.
8. **asset-drift** - Is the adapted copy a change to keep, or drift to resolve? The scanner
   compares each copy with `maintenance/assets.lock` and the installed plugin; only copies
   unchanged since their lock row are updated, adapted ones are reported with their diff.

## Notes on the pre-stages in this repository

`scripts/maintenance-scan.sh` keys its package checks off `DESCRIPTION` (R) and
`pyproject.toml` / `requirements.txt` (Python) **at the repository root**, and this repo has
none of them. So the pre-stages cover only part of each job here:

- `dead-exports` stops with exit 3 ("Nothing to scan").
- `deps-audit` prints `[skipped]` for the R and Python package audit and runs only the
  Renovate/Dependabot check.
- `test-flakiness` greps `test/` and `tests/` as in any repo.

A run must treat exit 3 and `[skipped]` as "no tooling coverage", not as "nothing found", and
say so in the report instead of inventing findings by hand.

The catalog-relevant analogues in this repository are:

| Job | What it means here |
|---|---|
| `deps-audit` | the SHA-pinned actions in `plugins/repo-maintenance/assets/ci/*.yml` that ship to every target repo (newer releases, advisories, breaking changes), the minimum tool versions named in `plugins/repo-maintenance/README.md` (uv 0.11.22+ for `uv audit`), the zizmor `version` pinned in `assets/ci/github-maintenance-gate.yml` (Dependabot bumps the action SHA, not this input), and the Bats release tags pinned in `plugins/repo-maintenance/skills/prek-hooks/references/fragments/bats.yaml` and vendored under `test/bats/` (newer tags via `git ls-remote --tags`; Dependabot does not cover them, its submodule updates track the branch head) |
| `doc-drift` | both READMEs and `SKILL.md` against what `assets/` actually contain (job list vs. template, gate list vs. `assets/ci/`, scanner jobs vs. `maintenance-scan.sh`) |
| `dead-exports` | assets, scanner sub-commands or catalog jobs nothing references |
| `error-edges` | `maintenance-scan.sh`, `maintenance-new-deps.py`, `maintenance-r-advisories.py` and `maintenance-assets.py` (with `maintenance_assets/`) paths that turn a failure into an empty result |
| `test-flakiness` | `tests/test_python_eol.py`, `tests/test_plugin_manifests.py`, `tests/test_gate_template.py`, `tests/test_r_advisories.py`, `tests/test_new_deps.py` and `tests/test_assets_*.py` (offline unittests) and the Bats suite `test/*.bats`, all part of the baseline; `test/setup-hooks.bats` calls `prek update`, which needs network and only warns without it |
| `perf-quickwins` | runtime of `maintenance-new-deps.py` (one HTTP call per package) |
| `semantic-duplication` | the same rule stated in several places (README, plugin README, SKILL.md, template) |
| `asset-drift` | the one scanner job whose scanner is `maintenance-assets.py check`, not `maintenance-scan.sh`. Report only: run the in-tree scanner `python3 plugins/repo-maintenance/assets/maintenance-assets.py check --ci github`. This repo has no `maintenance/assets.lock` and gets none (its scanner is a symlink, skipped; its gate is adapted, so `unknown`), so there is nothing to `update`. What remains is this catalog against `assets/MAINTENANCE.template.md`: a `missing-job` is appended in a PR, a `changed-job` or `changed-question` is reported |

## Backlog

*(empty)*

## Run history

| Date | Job | Output | PR |
|---|---|---|---|
| 2026-10-08 | *(bootstrap)* | catalog + scanner symlink + gitleaks gate | maintenance/init-2026-10-08 |
| 2026-10-08 | `deps-audit` | report | maintenance/deps-audit-2026-10-08 |
| 2026-10-08 | `doc-drift` | PR | maintenance/doc-drift-2026-10-08 |
| 2026-10-09 | `dead-exports` | PR | maintenance/dead-exports-2026-10-09 |
| 2026-10-18 | `error-edges` | report | maintenance/error-edges-2026-10-18 |
| 2026-10-20 | `test-flakiness` | report (0 findings) | maintenance/test-flakiness-2026-10-20 |
| 2026-10-25 | `deps-audit` | report (2 findings) | maintenance/deps-audit-2026-10-25 |
| 2026-10-28 | `perf-quickwins` | report (0 findings) | maintenance/perf-quickwins-2026-10-28 |
| 2026-10-30 | `semantic-duplication` | report (0 findings) | maintenance/semantic-duplication-2026-10-30 |
| 2026-10-31 | `doc-drift` | PR (5 doc fixes) | maintenance/doc-drift-2026-10-31 |
| 2026-10-31 | `dead-exports` | report (0 findings) | maintenance/dead-exports-2026-10-31 |
| 2026-11-02 | `asset-drift` | report (2 findings) | maintenance/asset-drift-2026-11-02 |
| 2026-11-06 | `deps-audit` | report (3 findings) | maintenance/deps-audit-2026-11-06 |

## Sunset condition

Review date 2026-12-01. Fewer than four runs or not a single merged maintenance PR ->
replace with a manual checklist and uninstall the plugin.
