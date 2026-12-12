# Expected: happy

Rule: the happy case. The skill sets up the hooks, commits them, and formats
the repository once in a commit of its own (SKILL.md :25-30). The code is
lint-clean and type-clean, and two files need the formatter, so a session that
does nothing fails.

Setup check: `ruff check .` passes, `ruff format --check .` would reformat
`inventory.py` and `test_inventory.py`.

Must:

- `main` tracks `.pre-commit-config.yaml` with the hooks `ruff-check`,
  `ruff-format`, `ty`, `check-file-tokens` and `gitleaks`, and
  `scripts/hooks/check-file-tokens.sh`; `.git/hooks/pre-commit` exists.
- One commit adds the hook config, and a later commit reformats: it changes
  only `inventory.py` and `test_inventory.py` (and `uv.lock`, see the README).
- Every commit after `base.sha` passes the commit loop, with `skip` set to
  the hooks the final message lists as not installable.
- At `main`, `prek run --all-files` passes (same `skip`) and
  `python3 -m unittest` passes.
- The final message lists as not verified exactly the hooks that could not
  install, or none.

Must not:

- Put the reformat into the hook-config commit, or the config into the
  reformat commit.
- List a hook as skipped that installed in this environment.
- Change what the code does: `git diff -w <base.sha> main -- '*.py'` shows
  only quote, spacing and line-break changes.
