# MAINTENANCE - maintenance catalog

<!--
Source: prompt idea by Fabian Distler, 2026-09-01, developed with skill `idee-zu-artefakt`.
Run by: plugin `repo-maintenance`, skill `maintenance-run`.
Review date: 2026-12-01 - see sunset condition below.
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
   too. No commit to the default branch.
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
| security-footguns | gitleaks, bandit, ruff default rules (`BLE001`, `S110`, `ASYNC`) + prek hooks (gitleaks on commit) |
| dead-code (local vars/imports) | `ruff F401/F841`, `lintr::object_usage_linter` |
| workflow security | zizmor (GitHub Actions) |
| invisible characters in instruction files | `maintenance-instruction-unicode.py` in the maintenance gate |
| deps-audit, scan half (uv projects) | `uv audit`: blocking on lockfile PRs, weekly report |
| new dependencies (slopsquatting) | `maintenance-new-deps`: report on PRs that add a dependency |
| copyleft dependencies (GPL/AGPL, uv projects) | `maintenance-licenses`: blocking on lockfile PRs |
| missing or unused dependencies (uv projects) | `maintenance-licenses` (deptry): blocking on lockfile PRs |

The language rows apply only once the repo has a package manifest. Without one, the gate skips
its ruff, bandit and lintr steps, and the bootstrap installs neither the `uv audit` and
`maintenance-licenses` workflows (need `uv.lock`) nor `maintenance-new-deps` (needs
`pyproject.toml`, `requirements.txt` or `DESCRIPTION`); all three are GitHub-only. Then only gitleaks, the instruction-unicode check and, on
GitHub, zizmor run: do not count a row as covered until its check runs in this repo.

Only the open question stays in the catalog: `dead-exports` (exports across the package boundary)
and the triage half of `deps-audit`.

## Preconditions per run

- Clean working tree. The run switches a clean checkout to the default branch and
  fast-forwards it itself; a dirty tree stops the run.
- Baseline recorded: `R CMD check` / `pytest` **before** the run.
- Red or missing baseline -> report jobs only.

## Jobs

| # | Job | Scanner | Output | Cooldown |
|---|---|---|---|---|
| 1 | `deps-audit` | yes | Report | 7d |
| 2 | `doc-drift` | no | PR | 14d |
| 3 | `dead-exports` | yes | PR | 14d |
| 4 | `error-edges` | no | Report | 14d |
| 5 | `test-flakiness` | yes | PR | 30d |
| 6 | `perf-quickwins` | no | Report | 30d |
| 7 | `semantic-duplication` | no | Report | 30d |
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

## Backlog

*(empty)*

## Runs

Every run adds one record, `maintenance/runs/<YYYY-MM-DD>-<job>.md` (date, job, output,
baseline, PR branch, report), and edits nothing else that runs share except *Backlog*: work
the diff budget left (rule 5), and the bullets `mutation-survivors` rewrites on every run. So
open maintenance PRs can conflict only in *Backlog*. Last run, score and the next due job are
derived from these records by `maintenance-runs.py due`; this file holds only the catalog.
Only merged runs count: a record reaches the default branch with its PR.

## Sunset condition

Review date 2026-12-01, then at every later review. A job's yield is counted per run: issues
filed from its report that a merged PR closed, plus its merged change PRs. A job whose last
three runs (all its runs, if it has fewer) yielded nothing is retired with the cooldown `off`.
The run records name each run's report and PR branch, so no extra tooling is needed. If every
job is retired, replace the plugin with a manual checklist and uninstall it.
