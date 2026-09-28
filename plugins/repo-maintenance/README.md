# repo-maintenance

Maintenance runs for R and Python repos. Each run of `/maintenance-run` executes exactly
one due job from the `MAINTENANCE.md` catalog in the target repo and opens one pull request
on `maintenance/<job>-<YYYY-MM-DD>`, containing either a small change or a report.

The plugin never changes behavior. It edits only docs, dead exports, and test
infrastructure, keeps every diff under 300 lines, and never commits to the default branch.

## Quick start

Requirements:

- `git` and `gh`, authenticated for the target repo. `gh` opens PRs and detects open
  maintenance PRs.
- R projects: `renv` and `curl` for `renv::vulns()`; optionally `oysteR` and `lintr`.
- Python projects: `uv` / `uvx` for `uv audit` (uv 0.12+), `pip-audit` (projects without
  `uv.lock`), `ruff`, `vulture`, and `bandit`.

The scanner reports missing tools instead of silently skipping them.

```bash
claude plugin marketplace add fabiandistler/repo-maintenance
claude plugin install repo-maintenance@repo-maintenance
```

In the target repo, start from a clean working tree on the default branch, then run
`/maintenance-run` in Claude Code.

**First run (bootstrap).** If `MAINTENANCE.md` does not exist, the run opens one PR on
`maintenance/init-<YYYY-MM-DD>` and stops. The PR adds:

- `MAINTENANCE.md`, the catalog, copied from
  [`assets/MAINTENANCE.template.md`](assets/MAINTENANCE.template.md)
- `scripts/maintenance-scan.sh`, the scanner
- the CI gates the repo is missing. Existing gates are left alone and listed in the PR.
  On GitHub that is `maintenance-gate` (plus zizmor for workflow security) and, for uv
  projects, `maintenance-deps-audit`.

**Every later run** picks one due job, runs it, and ends with this summary:

```
Job:       <name> (score <x.xx>, cooldown <n>d)
Skipped:   <jobs with an open PR or score < 1>
Result:    <n findings, m of them in the PR>
PR:        <url or "no PR - report only">
Next job:  <name> (due from <date>)
```

## How a job is chosen

```
score = (today - last_run) / cooldown_days
```

The highest score wins. A job that has never run scores infinity. Ties go to catalog
order, and a score below 1 means not due. A job with an open `maintenance/` PR is skipped
as in progress. When nothing is due, the run reports that and ends. That counts as a
successful run.

Scoring is relative on purpose. If jobs were picked by absolute date, the 7-day job would
take every slot.

The cooldown starts when the PR is merged. Until then, the skip rule keeps an unmerged PR
from being duplicated.

## The dividing line: CI gate, scanner, or agent

A job belongs in the catalog only if a question is still open after the tools have run.

| Layer | Decides | Examples |
|---|---|---|
| CI gate (blocks) | The tool | gitleaks, ruff `E,F,B,S`, bandit, lintr `object_usage` / `unused_import`, zizmor, `uv audit` on lockfile PRs |
| Scanner (finds) | `maintenance-scan.sh` | `renv::vulns`, oysteR, pip-audit (no `uv.lock`), vulture, grep candidates |
| Catalog (judges) | `maintenance-run` | Breaking-change risk, is this export really dead, doc drift |

This is why the catalog has six jobs, not the seven first planned. `security-footguns` moved
entirely into the CI gate. `dead-code` was narrowed to `dead-exports`, the part no linter can
judge across the package boundary.

`deps-audit` is split the same way. For uv projects the scan runs in CI
(`maintenance-deps-audit`): it blocks a PR that touches `uv.lock` or `pyproject.toml`, and a
weekly scheduled run only reports. Advisories keep arriving for an unchanged lockfile, so a
blocking scan on every PR would turn red for reasons the author did not cause. The catalog
job triages that weekly report.

## Job catalog

| Job | Open question the run answers |
|---|---|
| `deps-audit` | Will these updates break me? Does this advisory hit code we call? |
| `doc-drift` | Do the docs still describe what the code does? |
| `dead-exports` | Is this export really dead outside the package? |
| `error-edges` | Where does the code swallow an error silently? |
| `test-flakiness` | Is the time, randomness, or network dependency intentional? |
| `perf-quickwins` | Measurably slow, or just ugly? |

The template is the source of truth for cooldowns and output type (PR or report):
[`assets/MAINTENANCE.template.md`](assets/MAINTENANCE.template.md). Evidence rules and abort
criteria per job are in
[`skills/maintenance-run/references/jobs.md`](skills/maintenance-run/references/jobs.md).
Once bootstrapped, each target repo's own `MAINTENANCE.md` is what the skill reads.

## Plugin layout

```
plugins/repo-maintenance/
  skills/maintenance-run/SKILL.md            run procedure: job choice, diff budget, PR, status
  skills/maintenance-run/references/jobs.md  per-job details and evidence rules
  assets/MAINTENANCE.template.md             catalog, copied into the repo on the first run
  assets/maintenance-scan.sh                 deterministic scanner (deps-audit, dead-exports, test-flakiness)
  assets/ci/                                 CI gates: GitHub Actions (gate + deps audit), Azure Pipelines, pre-commit
```

## Sunset condition

Review date: 2026-12-01. If there have been fewer than four runs by then, or not a single
merged maintenance PR, the plugin is not earning its keep. At that point, replace it with a
manual checklist and uninstall it. A maintenance agent whose PRs go unmerged only creates
noise.

The zizmor job has its own review date: 2027-03-01. If it has not produced a single finding
in any target repo by then, raise it to `persona: pedantic` or remove it.

Origin: prompt idea by Fabian Distler, 2026-09-01, developed with the `idee-zu-artefakt` skill.
