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
| Last run | 2026-10-18 |
| Last job | `error-edges` (PR pending merge) |
| Next due job | `deps-audit` (due since 2026-10-15) |
| Baseline status | **red**, 2026-10-18, 5/6, ruff 0.17.1: `ruff check .` fails (3 findings in `maintenance-new-deps.py`: I001, FURB162, UP017) - report jobs only until fixed (see *Baseline*) |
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
6. **Behavior is never changed.** Changes only to docs, dead exports, and test
   infrastructure - and only with identical check status before and after the run.

## What does NOT belong in this catalog

Anything a tool answers conclusively belongs in the CI gate, not in an agent run. A job that
regularly finds nothing when CI is green only burns rotation slots.

| Once planned as a job | Runs in CI instead |
|---|---|
| security-footguns (secrets) | `maintenance-gate` -> gitleaks |
| workflow security of the shipped gates | baseline below -> zizmor over `assets/ci/` |

## Preconditions per run

- Clean working tree, on the default branch, `git fetch` has run.
- Baseline recorded **before** the run - see *Baseline* below. This repo is neither an R
  package nor a Python package, so `R CMD check` and `pytest` do not apply as written.
- Red or missing baseline -> report jobs only.

## Baseline

Captured before the run and reproduced identically afterwards:

```bash
A=plugins/repo-maintenance/assets
uvx ruff@latest check .
uvx --from shellcheck-py shellcheck -S warning $A/maintenance-scan.sh
python3 -m py_compile $A/maintenance-new-deps.py
uvx zizmor --offline --persona=regular --min-severity=medium $A/ci/github-*.yml
uvx --from actionlint-py actionlint $A/ci/github-*.yml
python3 -c "import json; [json.load(open(f)) for f in ['.claude-plugin/marketplace.json', 'plugins/repo-maintenance/.claude-plugin/plugin.json']]"
python3 -m unittest tests/test_python_eol.py
```

Seven checks. Record the ruff version the baseline resolved to and reproduce with that exact
`ruff@X.Y.Z`. `zizmor --offline` because online audits need a GitHub token.

`scripts/maintenance-scan.sh` is a symlink to `plugins/repo-maintenance/assets/maintenance-scan.sh`,
so the scanner the runs use is always the one this repo ships.

A run here must never change the plugin's behavior (`SKILL.md` procedure, scanner logic,
gate contents): those are product changes for a normal PR, not maintenance.

## Jobs

| # | Job | Scanner | Output | Cooldown | Last run |
|---|---|---|---|---|---|
| 1 | `deps-audit` | yes | Report | 7d | 2026-10-08 |
| 2 | `doc-drift` | no | PR | 14d | 2026-10-08 |
| 3 | `dead-exports` | yes | PR | 14d | 2026-10-09 |
| 4 | `error-edges` | no | Report | 14d | 2026-10-18 |
| 5 | `test-flakiness` | yes | PR | 30d | - |
| 6 | `perf-quickwins` | no | Report | 30d | - |
| 7 | `semantic-duplication` | no | Report | 30d | - |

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

## Notes on the pre-stages in this repository

`scripts/maintenance-scan.sh` keys off `DESCRIPTION` (R) and `pyproject.toml` /
`requirements.txt` (Python) **at the repository root**, and this repo has none of them.
All three pre-stages therefore return empty here. A run must treat an empty pre-stage as
"no tooling coverage", not as "nothing found", and say so in the report instead of
inventing findings by hand.

The catalog-relevant analogues in this repository are:

| Job | What it means here |
|---|---|
| `deps-audit` | the SHA-pinned actions in `plugins/repo-maintenance/assets/ci/*.yml` that ship to every target repo (newer releases, advisories, breaking changes), and the minimum tool versions named in `README.md` (uv 0.12+ for `uv audit`) |
| `doc-drift` | both READMEs and `SKILL.md` against what `assets/` actually contain (job list vs. template, gate list vs. `assets/ci/`, scanner jobs vs. `maintenance-scan.sh`) |
| `dead-exports` | assets, scanner sub-commands or catalog jobs nothing references |
| `error-edges` | `maintenance-scan.sh` and `maintenance-new-deps.py` paths that turn a failure into an empty result |
| `test-flakiness` | `tests/test_python_eol.py` (offline unittest, part of the baseline) and `tests/test-setup-hooks.sh` (acceptance test, needs `prek` and network, so not in the baseline) |
| `perf-quickwins` | runtime of `maintenance-new-deps.py` (one HTTP call per package) |
| `semantic-duplication` | the same rule stated in several places (README, plugin README, SKILL.md, template) |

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

## Sunset condition

Review date 2026-12-01. Fewer than four runs or not a single merged maintenance PR ->
replace with a manual checklist and uninstall the plugin.
