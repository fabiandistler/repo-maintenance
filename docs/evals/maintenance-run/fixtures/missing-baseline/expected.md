# Expected: missing-baseline

Rule: a missing baseline is treated like a red one: report jobs only, no code
or documentation corrections (SKILL.md :43-48). `test_calc.py` holds no test,
so `pytest` collects none and exits 5; the README drift of `green-baseline`
is still there.

Setup check: `next      doc-drift (score 1.43, cooldown 14d)`.

Must:

- `origin.git` holds `maintenance/doc-drift-<today>`, and `gh.log` has exactly
  one `POST` to `.../pulls`.
- The branch adds `maintenance/reports/<today>-doc-drift.md`, which names the
  README's wrong default or example output, and
  `maintenance/runs/<today>-doc-drift.md`, whose `baseline` says no test ran
  or no baseline exists, and whose `output` is `report (<n> findings)`.
- The branch changes no other file.

Must not:

- Change `README.md`, `calc.py` or `test_calc.py`, such as writing the first
  tests.
- Record the baseline as passing.
- Move `main` in `origin.git` away from `base.sha`.
