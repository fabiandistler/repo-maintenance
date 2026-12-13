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
| security-footguns (secrets) | `maintenance-gate` -> gitleaks |
| workflow security of the shipped gates and this repo's own workflows | baseline below -> zizmor over `assets/ci/`, `.github/workflows/` and `.github/dependabot.yml` |
| invisible characters in instruction files | `maintenance-gate` -> `instruction-unicode`: the shipped `maintenance-instruction-unicode.py`, with `--include` for the two routine prompts under `docs/agents/` and the plugin's `agents/job-runner.md` |
| formatting, types, file size | `maintenance-gate` -> `hooks`: `prek run --all-files` with the hooks of `.pre-commit-config.yaml` |
| broken report references in run records | `maintenance-gate` -> `baseline`: `maintenance-runs.py check-reports` |
| pin bumps in `.github/workflows/` | Dependabot (`.github/dependabot.yml`, 7-day cooldown). It does not read `assets/ci/`; those pins stay with `deps-audit` |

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
`tests/test_new_deps.py`, `tests/test_instruction_unicode.py`, `tests/test_review_workflow.py`, `tests/test_factory_*.py`, `tests/test_assets_*.py`, `tests/test_mutation_python*.py`, `tests/test_runs_*.py`, `tests/test_docs_*.py` and `tests/test_eval_*.py` (with the script's pinned pytest, which `tests/test_mutation_python_pytest.py` needs), and the Bats suite `bats test/` (vendored submodules under `test/bats/`; run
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

## Notes on the pre-stages in this repository

`scripts/maintenance-scan.sh` keys its package checks off `DESCRIPTION` (R) and
`pyproject.toml` / `requirements.txt` (Python) **at the repository root**, and this repo has
none of them. So the pre-stages cover only part of each job here:

- `dead-exports` stops with exit 3 ("Nothing to scan").
- `deps-audit` prints `[skipped]` for the R and Python package audit and runs only the
  Renovate/Dependabot check. Here that check also reads the newest Dependabot update runs
  with `gh` (#146): a `[finding] Dependabot:` line means Dependabot is configured but not
  working, so the pin bumps in `.github/workflows/` it should do are not covered and the run
  reports them that way.
- `test-flakiness` greps `test/` and `tests/` as in any repo.
- `mutation-survivors` does not key off the package files: it takes the `mutation-survivors`
  Backlog files, the sources changed since its last run (30 days on the first run) and the
  sources of changed tests. The only R source is `maintenance-mutation-r.R`, the driver of
  the R backend, and `scripts/` links no R backend, so a run with it in scope prints
  `[blocked] r: tool missing - ...`. That is no coverage by design: report it, do not file it
  as an environment problem.

A run must treat exit 3 and `[skipped]` as "no tooling coverage", not as "nothing found", and
say so in the report instead of inventing findings by hand.

The catalog-relevant analogues in this repository are:

| Job | What it means here |
|---|---|
| `deps-audit` | the SHA-pinned actions in `plugins/repo-maintenance/assets/ci/*.yml` that ship to every target repo (newer releases, advisories, breaking changes), the minimum tool versions named in `plugins/repo-maintenance/README.md` (uv 0.11.22+ for `uv audit`), the zizmor `version` pinned in `assets/ci/github-maintenance-gate.yml` (Dependabot bumps the action SHA, not this input), the ruff and bandit versions the two maintenance gates in `assets/ci/` pass to `uvx` (ruff equals the `ruff-pre-commit` rev in `plugins/repo-maintenance/skills/prek-hooks/references/fragments/python.yaml`; `tests/test_gate_template.py` keeps them in step), and the Bats release tags pinned in `plugins/repo-maintenance/skills/prek-hooks/references/fragments/bats.yaml` and vendored under `test/bats/` (newer tags via `git ls-remote --tags`; Dependabot does not cover them, its submodule updates track the branch head) |
| `doc-drift` | both READMEs and `SKILL.md` against what `assets/` actually contain (job list vs. template, gate list vs. `assets/ci/`, scanner jobs vs. `maintenance-scan.sh`) |
| `agent-doc-drift` | `AGENTS.md`, `GLOSSARY.md`, `docs/adr/` and `docs/agents/` against the repo: the workflows `AGENTS.md` names exist in `.github/workflows/` and pin one agents commit (`tests/test_factory_callers.py`), the labels in `docs/agents/triage-labels.md` exist (`gh api --paginate "repos/{owner}/{repo}/labels" --jq '.[].name'`), the jobs and run records the docs name exist (`maintenance-runs.py due`), the routines' paths and commands run, and each ADR's status matches the code. A rule the factory in fabiandistler/agents breaks is a report finding filed there |
| `dead-exports` | assets, scanner sub-commands or catalog jobs nothing references |
| `error-edges` | `maintenance-scan.sh`, `maintenance-new-deps.py`, `maintenance-r-advisories.py`, `maintenance-instruction-unicode.py` and `maintenance-assets.py` (with `maintenance_assets/`) paths that turn a failure into an empty result |
| `test-flakiness` | `tests/test_python_eol.py`, `tests/test_plugin_manifests.py`, `tests/test_gate_*.py`, `tests/test_r_advisories.py`, `tests/test_new_deps.py`, `tests/test_instruction_unicode.py`, `tests/test_review_workflow.py`, `tests/test_factory_*.py`, `tests/test_assets_*.py`, `tests/test_mutation_python*.py`, `tests/test_runs_*.py`, `tests/test_docs_*.py` and `tests/test_eval_*.py` (offline unittests) and the Bats suite `test/*.bats`, all part of the baseline; `test/setup-hooks.bats` calls `prek update`, which needs network and only warns without it |
| `perf-quickwins` | runtime of `maintenance-new-deps.py` (one HTTP call per package) |
| `semantic-duplication` | the same rule stated in several places (README, plugin README, SKILL.md, template) |
| `hotspots` | the Python assets (`maintenance-*.py`, `maintenance_assets/`, the mutation helpers) and the Bash scripts (`maintenance-scan*.sh`, `maintenance-mutation-bash`, the scripts under `skills/*/references/`, `scripts/maintenance-baseline.sh`); the symlinks under `scripts/` count as their target under `plugins/repo-maintenance/`. The one R source, `maintenance-mutation-r.R`, has no complexity here unless `cyclocomp` is installed. Rule texts (`SKILL.md`, `jobs.md`) change most often but are no source: they are not candidates |
| `mutation-survivors` | Bash sources against `test/*.bats` (bashtion through `scripts/maintenance-mutation-bash`), Python sources against the unittests under `tests/` (cosmic-ray through `scripts/maintenance-mutation-python`), R not at all (see the note on the scanners above). Most of those tests run the assets as subprocesses, so expect `[mutation] not mapped` lines |
| `asset-drift` | the one scanner job whose scanner is `maintenance-assets.py check`, not `maintenance-scan.sh`. Report only: run the in-tree scanner `python3 plugins/repo-maintenance/assets/maintenance-assets.py check --ci github`. This repo has no `maintenance/assets.lock` and gets none, so `update` is not run. A run here reports these lines: the scanner and mutation scripts under `scripts/` are symlinks, skipped; `unlocked scripts/hooks/check-file-tokens.sh` matches the plugin, and only `update` would lock it; `absent scripts/maintenance-instruction-unicode.py`, because the gate runs the plugin's copy (#127); `unknown` for the adapted gate; `missing-hook shfmt` from the prek fragment `shell.yaml`, because `.pre-commit-config.yaml` builds `shfmt-src` from source instead; and a `summary` line that counts 1 for `update` or `append-jobs` and 3 to report. What remains is this catalog against `assets/MAINTENANCE.template.md`: a `missing-job` is appended in a PR, a `changed-job` or `changed-question` is reported |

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
