# semantic-duplication report - 2026-10-30

Scope: the job never ran, so the scope is every Python/shell file under `plugins/` and
`scripts/` (the catalog's analogue: the same rule stated in several places). The scanner does
not apply to this job; this report is hand-compared and says so.

Baseline: green, 8/8 (`scripts/maintenance-baseline.sh`).

## Result: no findings

### Candidate: three HTTP fetch blocks

- Where: `maintenance-new-deps.py:237` (`fetch`), `maintenance-python-eol.py:load_eol_table`,
  `maintenance-r-advisories.py:main` (urlopen with a User-Agent and timeout).
- Not equivalent: `fetch` decodes to text and turns every network error into `(0, "")`; the
  EOL loader decodes strictly and raises; the advisory loader returns raw bytes (a zip) and
  raises. The scripts are vendored one by one into target repos, so a shared helper would
  couple them. Same shape, different contract: not a duplicate.

### Candidate: `minor_key` / `lower_bound` vs `parse_version`

- Where: `maintenance-python-eol.py:90` against `maintenance-r-advisories.py:105`.
- `minor_key("3.10.2")` returns `(3, 10)`, `parse_version("3.10.2", ...)` returns `(3, 10, 2)`.
  One truncates PEP 440 to major.minor, the other keeps every R version component and rejects
  anything else. Different input grammar and output: not a duplicate.

### Candidate: `tighter_low` / `tighter_high`

- Mirror images (`max` vs `min`) for the two ends of an interval; they differ on every
  comparison. Not a duplicate.

### Candidate: rules restated in several places

- `## Rules` in `MAINTENANCE.md` and in `assets/MAINTENANCE.template.md`: `diff` of the two
  blocks is empty. The copy is intentional (the template is the source for target repos) and
  currently identical, so there is no drift to report.
- Score formula and "300 lines" in README, plugin README and `SKILL.md`: same wording and
  numbers everywhere (`git grep -n '300 lines'`). No contradiction.

### Speculative abstraction

- `not_checked(status, what="lookup")` (`maintenance-new-deps.py:249`): one caller passes
  `what` (`"archive lookup"`, line 300), so the parameter is used.
- No wrapper that only forwards to a single call was found in the files above.

## Not covered

Shell scripts (`setup-hooks.sh`, `maintenance-scan.sh`, `check-file-tokens.sh`) were only
checked for repeated functions by name, not compared line by line; no same-name functions
exist across them. A deeper pass can follow once the files change.
