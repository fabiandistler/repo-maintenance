# error-edges report - 2026-11-30

Scope: the paths `MAINTENANCE.md` names for this job: `maintenance-scan.sh`,
`maintenance-new-deps.py`, `maintenance-r-advisories.py`, `maintenance-instruction-unicode.py`
and `maintenance-assets.py` with `maintenance_assets/`. Also `maintenance-runs.py`, the shipped
CI workflows under `plugins/repo-maintenance/assets/ci/` and `scripts/hooks/check-file-tokens.sh`.
The focus is code added or changed since the last error-edges run (2026-11-07, main at
`ed81e66`). This is a report only: each fix below changes the plugin's behavior, so this PR
applies none of them.

Baseline: `scripts/maintenance-baseline.sh` -> `baseline: 8/8 passed` (main at `c585498`).

## Findings

### 1. Dependabot check reads as healthy when it never judged a run

- Where: `plugins/repo-maintenance/assets/maintenance-scan.sh:289-292` (the Automation
  branch), `:123-127` (`github_origin`), `:153-154` (`dependabot_check`).
- Evidence (run 2026-11-30, with a stub `gh` on `PATH` and a repo that has only
  `.github/dependabot.yml`). `maintenance-scan.sh deps-audit` exits 0 and prints
  `Renovate/Dependabot is configured - the update work belongs there.` in all three of these
  cases, with no `[finding]`, `[skipped]` or `[not checked]` line:
  1. The origin is an SSH host alias (`git@github-work:owner/repo.git`). `github_origin` does
     not match it, so `gh` is never called.
  2. The origin is `https://github.com/owner/repo` and the runs query succeeds but lists no
     completed Dependabot run. Dependabot never ran, or no Dependabot run is among the newest
     100 `dynamic` runs: the query reads one page, and CodeQL default setup and other dynamic
     workflows share that page.
  3. The query lists 2 completed runs, both `cancelled`. The cancelled finding needs
     `DEPENDABOT_RUNS` (3) of them, so a Dependabot that was added recently and whose runs
     always cancel stays silent.
  For comparison: 3 `cancelled` runs print the `[finding] Dependabot:` line and
  "configured but not working".
- Impact: this is the false-clean result #146 set out to remove. The deps-audit run reads
  "the update work belongs there" and reports the action pins and version bumps as covered
  by a Dependabot nobody has seen run. In case 1 the jobs.md text ("with a `github.com`
  `origin`") describes the scope, but the scanner output does not say the check was skipped.
- Proposal: print a line in each case instead of the "configured" message. For case 1,
  `[skipped] Dependabot update runs: origin is not a github.com URL`. For case 2,
  `[not checked]`, or a finding "no completed Dependabot update run found", plus `--paginate`
  or a filter on the Dependabot workflow path so other dynamic runs cannot push it off the page.
  For case 3, a finding when every completed run (at least 1) ended `cancelled`.

### 2. dead-exports skips a non-literal `__all__` without saying so

- Where: `plugins/repo-maintenance/assets/maintenance-scan.sh:349` (the inline Python of the
  `__all__` check: `getattr(node.value, "elts", [])`).
- Evidence (run 2026-11-30): a Python repo (`pyproject.toml`) with
  `pkg/__init__.py: __all__ = ["unused_a"] + ["unused_b"]` and
  `pkg/lit.py: __all__ = ["unused_c"]`, none of them referenced anywhere.
  `maintenance-scan.sh dead-exports` exits 0 and lists only `unused_c`. `unused_a` and
  `unused_b` appear neither as candidates nor under a `[not checked]` line. With only the
  `+` file the section prints `none`.
- Impact: an `__all__` that is a `BinOp` (`+` of lists, `[...] + other.__all__`), a call
  (`list(...)`, `sorted(...)`) or a name counts as found and checked, and reads as "no
  candidates". A file Python cannot parse already gets `[not checked]`; an `__all__` the check
  cannot read does not. `dead-exports` is retired here (cooldown `off`), but the scanner ships
  to every target repo, where the job may still run.
- Proposal: when an `__all__` value is not a list or tuple literal of strings, print
  `cannot read __all__ (not a literal): <file>:<line>` and exit 3, which the scanner already
  maps to `[not checked]`. An `AugAssign` (`__all__ += [...]`) literal stays readable as now.

## Checked and fine

- Findings 1 to 3 of 2026-11-07: fixed. `github-deps-audit.yml` now tolerates only exit 1
  (`|| [ "$?" -eq 1 ]`). dead-exports no longer runs vulture or ruff F822 through uvx, so a
  failed uvx fetch can no longer read as a clean scan; the new inline `__all__` check maps a
  traceback to `[not checked]`. The OSV CRAN check maps every exit other than 0, 3 and 6 to
  `[not checked]`, and `maintenance-r-advisories.py` and `maintenance-new-deps.py` read with
  `errors="replace"`.
- `dependabot_check`: a `gh` error on the runs or jobs query is `[blocked]` (exit 6). An
  unreadable runners list is `[not checked]` and the label finding stands without it.
- `uv tree --outdated` and `uv pip list --outdated`: a missing project environment is
  `[blocked]`, and `jobs.md` documents a tree without marks after a network error.
- `maintenance-instruction-unicode.py`: an unreadable file, invalid UTF-8 and an `--include`
  that is not tracked are each a finding (exit 1). `git` missing exits 6, and outside a work
  tree it exits 3. No path turns into an empty result.
- `maintenance-assets.py` (`own_commit`, `--plugin-sha` now optional): where the plugin cannot
  tell its commit, `copy` and `update` stop with exit 2 and say what to pass. The command does
  not run with an empty SHA.
- `maintenance_assets/hook_fragments.py`: no `.pre-commit-config.yaml` means no hook stanzas,
  so no fragment applies and nothing is reported. The same holds for a repo that uses
  `prek.toml`, which setup-hooks.sh did not write. An undecodable config raises
  (a traceback, exit 1), so the failure is visible. `check` prints no hook line when nothing
  was compared. That is not a swallowed error, because no fragment applies. Not filed.
- `scripts/hooks/check-file-tokens.sh` (new `--report`): a missing FILE stops with
  `No such file or directory` and exit 1 in both modes (checked), so it is not read as
  within the limit.
- `maintenance-runs.py` (`off` cooldown): a retired row skips `cooldown_days`, and any other
  cooldown that is not `<days>d` still raises `RepoProblem` (exit 3).
- `azure-maintenance-gate.yml` and `github-maintenance-gate.yml`: the new
  instruction-unicode step has no `|| true` and no `continue-on-error`.
