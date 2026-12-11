# asset-drift - 2026-12-11

Job: `asset-drift` (score 1.30, cooldown 30d). Baseline before: green, 8/8 passed.
Started from `main` at `d9b668f56c4380b4319cb31d7eb2a9fac00a4cbe`.

## Scanner output

`python3 plugins/repo-maintenance/assets/maintenance-assets.py check --ci github` (exit 0):

```
lock      maintenance/assets.lock: missing, no copy is locked
symlink   scripts/maintenance-scan.sh <- assets/maintenance-scan.sh: symlink, not a copy: skipped
symlink   scripts/maintenance-scan-update-automation.sh <- assets/maintenance-scan-update-automation.sh: symlink, not a copy: skipped
symlink   scripts/maintenance-scan-mutation.sh <- assets/maintenance-scan-mutation.sh: symlink, not a copy: skipped
symlink   scripts/maintenance-mutation-bash <- assets/maintenance-mutation-bash: symlink, not a copy: skipped
symlink   scripts/maintenance-mutation-python <- assets/maintenance-mutation-python: symlink, not a copy: skipped
absent    scripts/maintenance-instruction-unicode.py <- assets/maintenance-instruction-unicode.py: applies to this repo, no file and no lock row: report
unlocked  scripts/hooks/check-file-tokens.sh <- skills/prek-hooks/references/check-file-tokens.sh: matches the plugin, but its lock row is missing or stale: `update` locks it
unknown   .github/workflows/maintenance-gate.yml <- assets/ci/github-maintenance-gate.yml: differs from the plugin, no lock row: report
catalog   MAINTENANCE.md states the template's jobs as the template does
missing-hook shfmt from skills/prek-hooks/references/fragments/shell.yaml: .pre-commit-config.yaml lacks it under the fragment's repo entry
summary   1 for `update` or `append-jobs`, 3 to report
```

The output is line for line what MAINTENANCE.md (*Notes on the pre-stages*, row
`asset-drift`) predicts for this repo. The catalog matches `assets/MAINTENANCE.template.md`:
no `missing-job`, `changed-job` or `changed-question`, so `append-jobs` has nothing to do.
This repo has no `maintenance/assets.lock` and gets none, so `update` is not run.

## Finding 1 - `.github/workflows/maintenance-gate.yml` is `unknown` (adapted on purpose)

`diff -u plugins/repo-maintenance/assets/ci/github-maintenance-gate.yml .github/workflows/maintenance-gate.yml`, summarized:

- Header comment replaced by one naming the deliberate omissions and added jobs (#143, #127, #138, #110, #33, #73, #98).
- `push.branches: [main, master]` -> `[main]`.
- Jobs `workflow-security` (zizmor), `python-lint` (ruff, bandit) and `r-lint` (lintr) removed.
- `secrets` (gitleaks): unchanged.
- `instruction-unicode`: runs the plugin's script by path with three `--include` paths instead of `scripts/maintenance-instruction-unicode.py`.
- Jobs `baseline` (`scripts/maintenance-baseline.sh` plus `maintenance-runs.py check-reports`) and `hooks` (`prek run --all-files`) added.

### Gate-weakening hunks

Every hunk checked against the list in `references/jobs.md`:

| Hunk | Weakens the gate? |
|---|---|
| `workflow-security` dropped | no - `scripts/maintenance-baseline.sh:140` runs `zizmor --offline --persona=regular --min-severity=medium` over the shipped gates, `.github/workflows/` and `.github/dependabot.yml`, and the `baseline` job runs that script on every PR (#110). This closes finding 2 of the 2026-11-02 run. |
| `python-lint` dropped | no - every step is gated on `hashFiles('pyproject.toml', 'requirements.txt')`, neither exists at the root, so the job never ran here; ruff runs in the baseline and the `hooks` job |
| `r-lint` dropped | no - gated on `DESCRIPTION`, which the repo lacks |
| `push.branches` without `master` | no - the `pull_request` trigger is unchanged; the repo has no `master` |
| `instruction-unicode` path and `--include` | no - same script, more files |

No `continue-on-error`, `|| true`, changed exit code or dropped `pull_request` trigger.

**Recommendation: keep the adaptation.** Nothing for the plugin to learn. No issue: leave as is.

## Finding 2 - `scripts/maintenance-instruction-unicode.py` is `absent`

The gate runs the plugin's copy at `plugins/repo-maintenance/assets/maintenance-instruction-unicode.py`
(#127), so a copy under `scripts/` would be a second, drifting copy of the same file.
`copy` is not run: it would also create `maintenance/assets.lock`, which this repo does not
have by design. **Leave as is.** No issue.

## Finding 3 - `scripts/hooks/check-file-tokens.sh` is `unlocked`

The file matches the plugin byte for byte; only the lock row is missing, and this repo keeps
no lock. Nothing drifts. **Leave as is.** No issue.

## Finding 4 - `missing-hook shfmt` from `shell.yaml`

`.pre-commit-config.yaml` runs the same repo and rev (`scop/pre-commit-shfmt` `v3.14.1-1`)
with the same args, but hook id `shfmt-src` instead of `shfmt`, to build the pinned shfmt
from source instead of downloading a GitHub release binary (comment at
`.pre-commit-config.yaml:69`). A deliberate local choice. **Leave as is.** No issue.

## Not covered

- The five `scripts/` symlinks: always current by design, skipped.
- Workflows other than `maintenance-gate.yml` in `.github/workflows/` (the factory callers)
  are not plugin assets and outside this job.
