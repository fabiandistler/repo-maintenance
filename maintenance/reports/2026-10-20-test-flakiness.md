# test-flakiness report - 2026-10-20

Scope: `tests/test_python_eol.py` and `tests/test-setup-hooks.sh`. The catalog row for this job
still reads "there are no tests"; #31 corrects it. Scanner: `scripts/maintenance-scan.sh
test-flakiness`.

Baseline: green, 6/6 (ruff 0.17.1). `python3 -m unittest tests/test_python_eol.py`: OK.

## Result: no findings

The scanner listed one candidate. It is intentional, so nothing is changed.

### Candidate: network dependency in `tests/test-setup-hooks.sh:76`

- What: `has_gitleaks_rev` checks that the generated config pins gitleaks to a `vX.` tag. The tag
  comes from `prek update`, which needs network access.
- Why intentional: the network fetch is the behavior under test (the comment at `:74` says the
  rev "must come from `prek update`"). A recorded fixture would test the fixture, not the
  setup script. The header documents the dependency ("Needs git, prek and network access"),
  and a missing `prek` exits 3 instead of failing a check.
- Consequence: the script is an acceptance test, not a unit test, and stays out of the
  baseline (as #31 records).

### Not flagged by the scanner, checked by reading

- `tests/test_python_eol.py`: the EOL table comes from `EOL_FIXTURE` written to a temp file;
  `maintenance-python-eol.py` reads `isEol` from that table and never calls the clock. No
  time, randomness or network dependency.
