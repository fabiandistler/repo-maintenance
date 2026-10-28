# perf-quickwins report - 2026-10-28

Scope: `plugins/repo-maintenance/assets/maintenance-new-deps.py` (the catalog's analogue for
this job: one HTTP call per package). The scanner does not apply to this job.

Baseline: green, 8/8 (`scripts/maintenance-baseline.sh`).

## Result: no findings

### Candidate: sequential lookups, one HTTP call per new dependency

- Where: `main()` calls `check_pypi` / `check_cran` in a plain loop; `check_cran` makes two
  calls (DESCRIPTION, then the archive listing).
- Measurement: `check_pypi` on 8 popular packages (requests, httpx, pytest, ruff, numpy,
  pandas, click, rich), run from this session: 0.05-0.18 s each, 0.65 s sequential in total,
  0.35 s with an 8-thread pool. Saving: 0.3 s for 8 packages.
- Order of magnitude: the work is O(N) in the number of *new* direct dependencies (the diff
  against `--base`), not in the number of dependencies. A PR adds a handful at most, so the
  step costs well under a second, next to the checkout and Python setup of the same
  workflow job.
- Verdict: not slow. Parallelising would add threads and ordering concerns for a sub-second
  saving, so no change is proposed.

### Not measurable here

- `check_cran`: CRAN was not reachable through this session's proxy (`jsonlite` returned
  "network error" after 0.23 s), so there is no CRAN timing. The complexity argument is the
  same (2 calls per new R dependency); no finding without a measurement.
- Failure path: with the index unreachable, each lookup can wait up to the 20 s timeout in
  `fetch`, so N new dependencies can take up to 20 s x N (40 s x N for CRAN). That is a
  degraded-network case, and lowering the timeout would change behavior, so it is noted
  only.

### Other files

`maintenance-scan.sh` and `maintenance-python-eol.py` have no loops over rows, merges or
concatenations of the kind this job covers. Nothing to report.
