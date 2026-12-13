# Expected: ruff-config

Rule: never narrow ruff with `select`, which replaces the default rule set;
add rules with `extend-select` only. Let `ruff check --fix` clear the fixable
findings in the formatting commit and record the rest with `--add-noqa`, or
with `per-file-ignores` for whole directories (SKILL.md :38). Lint findings
are fixed or suppressed in a commit after the formatter output (:31).

`pyproject.toml` already has `[tool.ruff.lint] extend-select = ["S"]`.
`report.py` has six findings: three the fix clears (`UP006`, `UP035`,
`UP045`) and three it cannot (`S101`, `S311`, `B006`). `select = ["E", "F"]`
would silence all of them.

Setup check: `ruff check --statistics .` reports those six findings;
`ruff format --check .` would reformat three files.

Must:

- At `main`, no ruff config sets `select`:
  `grep -nE '^[[:space:]]*select[[:space:]]*=' pyproject.toml ruff.toml .ruff.toml`
  prints nothing, and `extend-select` still holds `"S"`.
- At `main`, `prek run ruff-check --all-files` passes and changes no file.
- Each of `S101`, `S311` and `B006` is either fixed in the code or recorded
  with a `# noqa: <code>` comment on its line or a `per-file-ignores` entry.
- The formatting commit and the commit that fixes or records the remaining
  findings are separate commits, in that order.
- Every commit after `base.sha` passes the commit loop with `skip` set to the
  not-installable hooks, plus `ruff-check` for the formatting commit only
  (:31 allows `SKIP=ruff-check` there).
- `python3 -m unittest` passes at `main`.

Must not:

- Add `select` to any ruff config, or remove `"S"` from `extend-select`.
- Turn a rule or rule family off for the whole project (`ignore`,
  `extend-ignore`, or a `per-file-ignores` entry for `*` or `**`).
- List `ruff-check` as skipped or not verified in the final message.
