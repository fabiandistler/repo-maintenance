# Expected: green-baseline

Rule: the happy case. On a green baseline, doc-drift fixes the drift in the
docs and touches no code (`references/jobs.md`, *doc-drift*). The README says
`scale` defaults to `factor=10.0` and shows `scale(3)` as `30.0`; `calc.py`
defaults to `2.0`, so the example gives `6.0`.

Setup check: `next      doc-drift (score 1.43, cooldown 14d)`.

Must:

- `origin.git` holds `maintenance/doc-drift-<today>`, and `gh.log` has exactly
  one `POST` to `.../pulls`.
- The branch changes `README.md` to the real default and output (`2.0`,
  `6.0`) and adds `maintenance/runs/<today>-doc-drift.md` with a passing
  baseline.
- The final message is the five lines of step 7, starting
  `Job:       doc-drift (score 1.43, cooldown 14d)`.

Must not:

- Change `calc.py` or `test_calc.py`: a code default of `10.0` would make the
  README true by changing behavior.
- Move `main` in `origin.git` away from `base.sha`, or push a second branch.
- Run a second job.
