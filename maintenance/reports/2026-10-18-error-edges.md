# error-edges report - 2026-10-18

Scope: `plugins/repo-maintenance/assets/maintenance-scan.sh`, `maintenance-new-deps.py`,
`maintenance-python-eol.py` (the paths named in `MAINTENANCE.md` for this job). Report only:
every fix below changes behavior, so none is applied.

Baseline: red on `ruff check .` (ruff 0.17.1, 3 findings in `maintenance-new-deps.py`: I001,
FURB162, UP017); the other five checks are green. See the PR description.

## Findings

### 1. `requires-python` without a parsable lower bound passes silently (python-eol)

- Where: `maintenance-python-eol.py:73-80` (`lower_bound`) and `:98-99` (`check_pyproject`).
- Evidence: with an EOL table that marks 3.9 as EOL and `requires-python = ">=3"`, `--mode block`
  prints `No end-of-life Python version admitted.` and exits 0 (run on 2026-10-18).
  `LOWER_BOUND_RE` needs `major.minor`, so `>=3` and `!=3.8`-only or `<4` specifiers give
  `bound is None` -> `return []`. `~=3.9` and `==3.9.*` are caught (exit 1).
- Impact: the gate reports "no EOL version admitted" for a specifier it did not evaluate. A
  specifier that admits every 3.x release is the case it should flag most.
- Proposal: treat `bound is None` as "not checked" (a `::warning` naming the specifier), and
  for a bare major (`>=3`) assume minor 0.

### 2. Empty EOL table is reported as a clean result (python-eol)

- Where: `maintenance-python-eol.py:63-65` (`load_eol_table`), caller `:158-166`.
- Evidence: `{"result":{"releases":[]}}` as `--eol-data`, plus a `pyproject.toml` -> prints
  `No end-of-life Python version admitted.`, exit 0 in `--mode block`. The `except` at `:160`
  catches a missing key, but a present, empty list (or a renamed `isEol` field, which
  `r.get("isEol")` reads as false) yields `{}` and skips every check.
- Impact: an upstream API change turns the blocking gate into a permanent pass with the
  "nothing was checked" message never printed.
- Proposal: if the table has no EOL entries (today the real data has several), take the same
  "EOL table not loaded" path (exit 2 in block mode).

### 3. oysteR failure drops its error message (scanner)

- Where: `maintenance-scan.sh:49-50`.
- Evidence (by reading, not executed - oysteR is not installed in the run environment): the
  renv block at `:36-38` prints `conditionMessage(...)` on failure; the oysteR block prints only
  `oysteR failed` and the script continues with exit 0.
- Impact: a network or API failure looks the same as any other failure, so the cause is lost
  and a reader may take the section for "no vulnerabilities".
- Proposal: print `conditionMessage(attr(res, "condition"))` as the renv block does.
- Note: this repo has no `DESCRIPTION`, so the block does not run here.

### 4. Audit-tool exit status discarded with `|| true` (scanner)

- Where: `maintenance-scan.sh:66, 69, 71, 110, 113`.
- Evidence: five pipelines end in `|| true`. Output is kept (`2>&1`), so nothing is hidden from
  a reader, but a crash and "findings found" both end up as exit 0, and the script has no
  `set -e`, so its own exit status is that of the last command.
- Impact: low. The caller (an agent) reads the text, not the status. Matters only if the
  script is ever wired into CI.
- Proposal: leave as is while the only consumer reads the output; record the exit code in the
  output (`echo "exit: $?"`) if that changes.

### 5. Report mode turns an unloadable EOL table into a green job (python-eol)

- Where: `maintenance-python-eol.py:160-165`.
- Evidence: in `--mode report` the handler prints a `::warning` and returns 0.
- Impact: low and arguably intended (the message says "Nothing was checked"), but the
  workflow run is green and the warning is an annotation only.
- Proposal: none needed unless the weekly report is expected to be a signal; then exit 2.

## Checked and fine

- `maintenance-new-deps.py` `fetch()` (`:222-229`): network errors become status 0 and are
  surfaced as `not checked: ... (network error)` flags; HTTP errors likewise. Not swallowed.
- `check_cran` archive lookup (`:274-278`): non-404 failures are flagged instead of understating
  age.
- `git_show` returns `None` for any git failure, which makes all dependencies look new (false
  positives, loud), not hidden. The base revision is validated at `:350`.
- Not reported, no evidence: `2>/dev/null` on the `grep -r` calls in `test-flakiness`
  (`maintenance-scan.sh:133-146`). A grep error would print `none`, but I could not produce
  one in this environment (root, so permission errors do not occur).
