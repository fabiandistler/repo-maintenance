# error-edges report - 2026-11-07

Scope: the paths named in `MAINTENANCE.md` for this job - `maintenance-scan.sh`,
`maintenance-new-deps.py`, `maintenance-r-advisories.py`, `maintenance-assets.py` with
`maintenance_assets/`, plus `maintenance-runs.py` and the shipped CI workflows under
`plugins/repo-maintenance/assets/ci/`. Focus on code added or changed since the last
error-edges run (2026-10-18). Report only: every fix below changes the plugin's behavior,
so none is applied.

Baseline: `scripts/maintenance-baseline.sh` -> `baseline: 8/8 passed` (main at `ed81e66`).

## Findings

### 1. Scheduled `uv audit` report turns an audit error into a green run with an empty SARIF

- Where: `plugins/repo-maintenance/assets/ci/github-deps-audit.yml:44` (step "uv audit (report)").
- Evidence (run 2026-11-07, uv 0.11.32): a project whose `pyproject.toml` gained a dependency
  after `uv lock` (stale lock). The step's command
  `uv audit --locked --preview-features audit-command --output-format sarif > uv-audit.sarif || true`
  exits 0 and leaves a 0-byte `uv-audit.sarif`; the same `uv audit` without `|| true` exits 2
  (`The lockfile at uv.lock needs to be updated, but --locked was provided`).
- Impact: `|| true` is there so exit 1 (findings) does not fail the weekly report, but it
  also hides exit 2 (stale lock, OSV or index unreachable). The scheduled run is green and the
  `uv-audit` artifact the deps-audit job triages is empty, which reads as "no findings".
- Proposal: tolerate only exit 1, e.g. `... > uv-audit.sarif || [ "$?" -eq 1 ]`, so exit 2
  fails the scheduled run.

### 2. dead-exports reports a uvx fetch failure as a clean scan, not as `[blocked]`

- Where: `plugins/repo-maintenance/assets/maintenance-scan.sh:235` (vulture) and `:238`
  (ruff F822).
- Evidence (run 2026-11-07): Python repo (`pyproject.toml`, one module with `__all__`), run
  as `UV_OFFLINE=1 UV_CACHE_DIR=<empty> maintenance-scan.sh dead-exports`. Both sections print
  uv's "No solution found ... vulture was not found in the cache" error, no `[blocked]` line
  is printed, and the scan exits 0.
- Impact: both checks ran on nothing, but the scanner's contract (exit 6, one `[blocked]`
  line per check, SKILL.md *Blocked scan* report plus an issue) is bypassed. Only a reader
  who scrolls the raw output notices; the deps-audit job has the same gap for `pip-audit`,
  but there it is documented in `references/jobs.md`, here it is not.
- Proposal: check that uvx can provide the tool before the scan (for example
  `uvx vulture --version >/dev/null 2>&1 || blocked "vulture" "unreachable - PyPI via uvx"`,
  same for ruff), or keep `|| true` and document the gap in `references/jobs.md` as for
  pip-audit.

### 3. OSV CRAN check crash is neither `[blocked]` nor "not checked" in the scanner

- Where: `plugins/repo-maintenance/assets/maintenance-scan.sh:143-147` (only exit 6 is
  handled) and `plugins/repo-maintenance/assets/maintenance-r-advisories.py:299`
  (`read_text(encoding="utf-8")` outside any `try`).
- Evidence (run 2026-11-07): an R package whose DESCRIPTION declares `Encoding: latin1` and
  has a non-ASCII author name (valid for R and CRAN). `maintenance-r-advisories.py` stops with
  `UnicodeDecodeError` and exit 1. `maintenance-scan.sh deps-audit` prints the traceback,
  then lists only `old.packages()` as blocked (Rscript absent in the test); the OSV check
  appears in neither the `[blocked]` list nor as "not checked". With Rscript present the
  scan would exit 0.
- Impact: the only R advisory check that needs no `renv.lock` silently drops out; exit codes
  other than 0, 3 and 6 (any unhandled exception) are treated as success.
- Proposal: in the scanner, treat any other non-zero exit of the script as not checked
  (a `[blocked]`-style line naming the exit code); in the script, read DESCRIPTION with
  `errors="replace"` or honour its `Encoding` field (dependency names are ASCII).

## Checked and fine

- Findings 1 and 2 of 2026-10-18 (`maintenance-python-eol.py`): fixed. `lower_bound` now
  reads a bare major and no bound means "every version admitted"; an EOL table without EOL
  entries raises `ValueError` ("no release marked EOL").
- Finding 3 of 2026-10-18 (oysteR message): the oysteR block is gone; the renv block prints
  `conditionMessage` and maps failures to `[blocked]`.
- Finding 4 of 2026-10-18 (`|| true` on audit tools): still present for `pip-audit`
  (`maintenance-scan.sh:185`) and `gh run list` (`:175`); the pip-audit case is now a
  documented known gap in `references/jobs.md`. Not refiled.
- `maintenance-r-advisories.py`: download errors (`OSError`, `HTTPException`) -> exit 6 and
  `[blocked]`; an unreadable or empty dump -> exit 3 with "not checked"; an unparsable range
  or constraint -> per-entry `NOT CHECKED`. Not swallowed.
- `maintenance-assets.py` and `maintenance_assets/`: malformed lock rows, missing catalog and
  bad dates raise `RepoProblem` (exit 3), refusals exit 4; an unreadable catalog becomes a
  reported `catalog-unreadable` line. No silent empty result found.
- `maintenance-runs.py`: a `--skip` name not in the job table is printed as
  `skip ...: not in the job table, ignored` (checked with `--skip error_edges`); a misnamed
  record raises `RepoProblem`.
- `maintenance-new-deps.py` `fetch()` and `git_show()`: unchanged in behavior since the last
  run, still loud (see 2026-10-18).
