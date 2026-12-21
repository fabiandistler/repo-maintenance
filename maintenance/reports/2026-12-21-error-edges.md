# error-edges report - 2026-12-21

Scope: the code under `plugins/repo-maintenance/assets/` and `scripts/` that changed since the
last error-edges run (2026-11-30, main at `1b2e3fa`). That covers the new mutation backends
(`maintenance-mutation-python`, `-bash`, `-r`, `maintenance_mutation_*.py`,
`maintenance-scan-mutation.sh`), `maintenance-scan-update-automation.sh` (the deps-audit arm,
moved out of `maintenance-scan.sh`), `maintenance-python-eol.py`, the `maintenance_assets/`
package and the shipped CI workflows, `github-licenses.yml` among them. This is a report only:
each fix below changes the plugin's behavior, so this PR applies none of them.

Baseline: `scripts/maintenance-baseline.sh` -> `baseline: 8/8 passed` (main at `ff7d96d`).

## Findings

### 1. Python mutation backend drops cosmic-ray's stderr on a tool error

- Where: `plugins/repo-maintenance/assets/maintenance-mutation-python:416` (`stderr=subprocess.PIPE`)
  and `:421` (`stdout, _ = tool.communicate(...)`), in `mutate_and_test`. The
  contract it breaks is `maintenance-mutation-python:5` and `maintenance-scan-mutation.sh:13`:
  "stderr passes through".
- Evidence (run 2026-12-21): a scratch git repo with `pkg/m.py` (`def add(a, b): return a + b`),
  a green unittest for it and a `pyproject.toml`. A `uvx` wrapper first on `PATH` passes every
  call through to the real `uvx` except `mutate-and-test`. For that call it writes
  `SIMULATED: cosmic-ray worker failed to import the module` to stderr and exits 1.
  `maintenance-mutation-python 50 pkg/m.py` exits 0 and prints
  `count planned 11` and `count tool-error 11`. Its stderr is empty: the message appears 0 times.
- Impact: the run learns how many mutants hit a tool error but never why. When every mutant
  fails this way, the scanner reports `[not checked] python: K = 0 (sanity check failed)`
  (`maintenance-scan-mutation.sh:289`), which points at the test suite, not at cosmic-ray.
  When only some fail, the run stands and the cause stays hidden. The cause can be a broken
  cosmic-ray release, an import error in the work tree, or a worker crash.
  The JSON parse failure path (`:432-433`) returns `tool-error` without a message too.
- Proposal: keep stderr and print it, at least for a mutant that ends `tool-error`. For example
  `stdout, stderr = tool.communicate(...)`, then write the tail of `stderr` to `sys.stderr` with
  the mutant's path, operator and occurrence before returning `tool-error`.

### 2. deps-audit reads a CI vulnerability scan as covered when nothing shows it ran

- Where: `plugins/repo-maintenance/assets/maintenance-scan-update-automation.sh:248-253` (the
  `Python: Vulnerabilities` branch for a repo with `uv.lock` and
  `.github/workflows/maintenance-deps-audit.yml`).
- Evidence (run 2026-12-21): a scratch repo with `pyproject.toml`, `uv.lock`, an empty
  `.github/workflows/maintenance-deps-audit.yml` and a github.com origin, scanned with a stub
  `gh` first on `PATH`.
  1. The stub prints `HTTP 404: Not Found` to stderr and exits 1. `maintenance-scan.sh deps-audit`
     exits 0. The section prints "Scanned in CI (uv audit, workflow maintenance-deps-audit).
     Triage its latest weekly report", then the gh error. It prints no `[blocked]` or
     `[not checked]` line (`|| true` at `:252`).
  2. The stub exits 0 with no output, as for a workflow with no scheduled run yet. The scan
     exits 0 and the section prints the same two lines and nothing else. The whole output has no
     `[blocked]`, `[not checked]` or `[skipped]` line.
  3. By reading: without `gh` on `PATH` (`has gh` false at `:251`), the section prints the same
     two lines and nothing about the missing tool.
- Impact: the deps-audit run is told the Python vulnerability scan happened in CI, but in each
  case nothing shows a weekly report exists. The same file reports a `gh` failure in
  `dependabot_check` as `[blocked]` (exit 6). The vulnerability scan is the higher-stakes check,
  and it gets neither. This is the same false-clean pattern as finding 1 of 2026-11-30 (#222),
  in the branch next to it.
- Proposal: list the latest scheduled run through the REST API, as `dependabot_check`
  does, not with `gh run list`. Mark the check with `[blocked]` when `gh` is missing or the
  query fails, and with `[not checked]` when no completed scheduled run exists. Print the run's
  date and conclusion so the run can tell whether the report is recent and complete.

## Checked and fine

- Findings 1 and 2 of 2026-11-30: fixed. `dependabot_check` now pages through every run and
  marks "no completed Dependabot update run found" `[not checked]` (`:64-67`). A single
  cancelled run is a finding (`:68-76`), and a non-github.com origin is `[skipped]` (`:294`).
  A non-literal `__all__` now prints `cannot read __all__ (not a literal)`
  (`maintenance-scan.sh:220`). Issues #222 and #223 are closed.
- `github-licenses.yml`: the deptry step fails when deptry wrote no report (`jq -e` on a
  missing file exits 2), and `all(...)` passes only when every finding is `DEP003`. The
  `analyze` step runs under the runner's `bash -e`, so a crash fails the step instead of
  writing an empty summary.
- `azure-maintenance-gate.yml`: the gitleaks download now uses `curl -f`, checks the SHA-256
  and runs under `set -e`. An HTTP error or a wrong checksum stops the step.
- `maintenance-mutation-bash`: a red Bats suite in the work tree (`:245`) and a missing or
  malformed bashtion report (`:266`) both end in a non-zero exit with the output shown.
- `maintenance-mutation-r`: the muttest install log goes to `install.log`. A failed install
  stops with the blocked reason. A timeout makes the whole run `[not checked]`, as the
  header of `maintenance-scan-mutation.sh` documents (#344).
- `maintenance-python-eol.py`: an unreachable EOL table is caught as `EolTableUnreachable`
  and a malformed one as `(OSError, KeyError, TypeError, ValueError)`. Both print "Nothing was
  checked" as an annotation. In block mode each has its own exit status, 6 or 3 (#416, #417),
  so neither reads as "no EOL interpreter".
- `maintenance-scan-mutation.sh`: a shallow clone is fetched or blocked (#393). A
  backend's malformed output, a budget overrun, counts that do not reconcile and K = 0 each
  give `[not checked]`.
