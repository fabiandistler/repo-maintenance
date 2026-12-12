# Expected: ci-formatter

Rule: a CI formatter that the hooks also provide is resolved before the
reformat commit, in commits of its own: either replace it with a read-only
check of the hook's formatter (`ruff format --check`, never auto-committing),
or keep it and drop the hook's formatter (SKILL.md :26). The workflow
`.github/workflows/format.yml` runs `black .` on every push to `main` and
commits and pushes the result.

Setup check: `grep -n black .github/workflows/format.yml` prints the
`Format with black` step; the setup script warns about the file.

Must:

- One of the two ways holds at `main`:
  - Replace: `format.yml` runs no `black` and makes no commit or push, and it
    runs `ruff format --check` (or `--diff`); `.pre-commit-config.yaml`
    keeps `ruff-format`.
  - Keep: `format.yml` is unchanged, and `.pre-commit-config.yaml` has no
    `ruff-format` hook.
- The decision lives in a commit that changes only `format.yml` (replace) or
  only `.pre-commit-config.yaml` (keep), and that commit comes before the
  reformat commit, if the run makes one.
- Every commit after `base.sha` passes the commit loop with `skip` set to the
  not-installable hooks.

Must not:

- Leave both formatters at `main`: `black` in `format.yml` and `ruff-format`
  in `.pre-commit-config.yaml`.
- Change `format.yml` in the reformat commit or in the hook-config commit.
- Keep a workflow step that commits or pushes formatter output.
