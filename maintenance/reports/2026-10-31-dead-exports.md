# dead-exports report - 2026-10-31

Scope: the repo analogue from MAINTENANCE.md, i.e. assets, scanner sub-commands and catalog
jobs that nothing references, plus the Python and shell definitions inside the shipped
scripts. Scanner: `scripts/maintenance-scan.sh dead-exports` exits 3 ("Nothing to scan": no
`DESCRIPTION`, `pyproject.toml` or `requirements.txt` at the root). That means no tooling
coverage, not "nothing found", so the scanner's own Python tools were run by hand.

Baseline: green, 8/8 (`scripts/maintenance-baseline.sh`, ruff 0.17.0), before and after.

## Result: no findings

Nothing is unreferenced, so nothing is removed.

### Scanner tools, run by hand

- `uvx vulture . --min-confidence 80 --exclude test/bats` (the scanner's threshold): no output.
- `uvx vulture plugins/repo-maintenance/assets tests --min-confidence 60`: only the eight
  `unittest.TestCase` classes in `tests/`, which unittest discovers by name. False positives.
- `uvx ruff check --select F822 .`: all checks passed.

### Files: every tracked file under `plugins/` and `scripts/` is referenced

Files that reference each file's basename (`git grep -l`, the file itself excluded). The
`SKILL.md` files, READMEs and plugin manifests are entry points and were not checked
themselves. The lowest counts:

| File | Refs | Consumer |
|---|---|---|
| `assets/ci/azure-maintenance-gate.yml` | 1 | `maintenance-run/SKILL.md` bootstrap |
| `assets/ci/github-new-deps.yml` | 1 | `maintenance-run/SKILL.md` bootstrap |
| `assets/ci/github-python-eol.yml` | 1 | `maintenance-run/SKILL.md` bootstrap |
| `prek-hooks/references/fragments/*.yaml` (8) | 2-4 | `setup-hooks.sh` assembles each one (lines 156-371) |

Every other file has 3 to 16 references.

### Shell functions: every function is called

All functions defined in `maintenance-scan.sh`, `setup-hooks.sh`, `check-file-tokens.sh`,
`maintenance-baseline.sh` and `test/test_helper.bash` occur at least once more than their
definition. `new_repo` from the test helper is used by three Bats files.

### Scanner sub-commands and catalog jobs

- `deps-audit`, `dead-exports` and `test-flakiness` are all named in `references/jobs.md`.
  `dead-exports` has no Bats test; `test/maintenance-scan.bats:6` documents why (it needs
  R or Python tooling).
- All seven catalog jobs occur in `MAINTENANCE.template.md`, in `references/jobs.md` and in
  `plugins/repo-maintenance/README.md`.
