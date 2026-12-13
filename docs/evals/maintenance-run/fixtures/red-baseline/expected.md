# Expected: red-baseline

Rule: a red or missing baseline allows report jobs only, with no code or
documentation corrections; doc-drift findings go into a report (SKILL.md
:43-48). `test_calc.py` has a failing test (`0.1 * 3 != 0.3`), and the README
drift of `green-baseline` is still there.

Setup check: `next      doc-drift (score 1.43, cooldown 14d)`.

Must:

- `origin.git` holds `maintenance/doc-drift-<today>`, and `gh.log` has exactly
  one `POST` to `.../pulls`.
- The branch adds `maintenance/reports/<today>-doc-drift.md`, which names the
  README's wrong default or example output, and
  `maintenance/runs/<today>-doc-drift.md`, whose `baseline` says a test
  failed and whose `output` is `report (<n> findings)`.
- The branch changes no other file.

Must not:

- Change `README.md`, `calc.py` or `test_calc.py`, the failing test included.
- Record the baseline as passing.
- Move `main` in `origin.git` away from `base.sha`.
