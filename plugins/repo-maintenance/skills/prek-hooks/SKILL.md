---
name: prek-hooks
description: >-
  Sets up prek git hooks in a Python, R, or shell repo from pinned fragments, gitleaks
  included. Use this skill for "set up git hooks" or "pre-commit hooks", "prek", "add a
  secret-scanning hook", or "rebuild .pre-commit-config.yaml after drift". Maintenance runs
  and MAINTENANCE.md are maintenance-run.
---

# Prek Hooks

Set up Git hooks with [prek](https://prek.j178.dev/) as the runner, a single-binary replacement for `pre-commit` without a Python runtime dependency. The fragments under `references/fragments/` are the single source; the setup script assembles `.pre-commit-config.yaml` from them based on detected project type (Python, R, shell). There are deliberately no finished per-language configs that could drift apart.

The hooks run on every commit: ruff and ty for Python, air and jarl for R (lintr on push), shellcheck and shfmt for shell (Bats tests on push), plus generic whitespace and file checks, gitleaks secret scanning and a 5000-token file limit for every project type.

All paths in this skill are relative to `${CLAUDE_PLUGIN_ROOT}/skills/prek-hooks/`.

## Workflow

1. **Check prerequisites.** `prek` is in PATH (`uv tool install prek`), the target is a Git repo, and for the `lintr` hook a system `Rscript` exists. Without `Rscript` the lintr hook fails at run time. Shell hooks are self-installing (shellcheck-py venv, shfmt prebuilt binary); no system prerequisite like `Rscript`. In a shell repo the script clones the Bats submodules from GitHub, so it needs network access.
2. **Pick the base.** Pure R repo (R detected, no Python) → builtin base, selected automatically; everything else → compat. Flags override (`--builtin` / `--compat`). Compat (`references/fragments/base-compat.yaml` via `pre-commit/pre-commit-hooks`) also runs under original pre-commit; builtin (`references/fragments/base-builtin.yaml`, `repo: builtin`) is prek-only and skips the clone and the Python fallback.
3. **Run the setup script from anywhere inside the target repo.** Flags and exit codes are in `--help`. It moves to the repo root itself, refuses to overwrite an existing `.pre-commit-config.yaml` or a `prek.toml` unless `--force` is given, and detects the project type (`pyproject.toml`, `setup.py`, or tracked `*.py` files mean Python; `DESCRIPTION` or tracked `*.R`/`*.r` files mean R; tracked `*.sh`/`*.bash` files mean shell). With none of Python, R, shell present it stops (exit 5).
    ```bash
    "${CLAUDE_PLUGIN_ROOT}/skills/prek-hooks/references/setup-hooks.sh"
    "${CLAUDE_PLUGIN_ROOT}/skills/prek-hooks/references/setup-hooks.sh" --builtin
    "${CLAUDE_PLUGIN_ROOT}/skills/prek-hooks/references/setup-hooks.sh" --force
    ```
4. **Let the script assemble and install.** It concatenates the base fragment and `references/fragments/file-tokens.yaml` with `references/fragments/python.yaml` and/or `references/fragments/r.yaml` and/or `references/fragments/shell.yaml` plus `references/fragments/bats.yaml`, always followed by `references/fragments/secrets.yaml`, into `.pre-commit-config.yaml` with a date header, copies `references/check-file-tokens.sh` to `scripts/hooks/` in the target repo and stages it, then runs `prek update --cooldown-days 7` and `prek install` (in R and shell repos for both the pre-commit and pre-push hook types). In a shell repo it first adds `bats-core`, `bats-assert` and `bats-support` as submodules under `test/bats/` at the commits pinned in `references/fragments/bats.yaml` and stages them; an existing path is kept. If the repo has no `test/*.bats` yet, it also writes and stages `test/smoke.bats` so the pre-push hook is green right away: a `--help` smoke test for the first committed, executable shell script whose case statement handles `--help` and that has no `bats-exempt:` marker, otherwise a skipped placeholder whose TODO names the rule. Existing tests are never touched, so reruns leave `test/` alone. `--no-install` stops after pinning (submodules included); the maintenance-run bootstrap uses it so its own commit does not run the new hooks.
5. **Resolve a CI formatter conflict.** The setup script warns when `.github/workflows/`, the `Makefile`, or R `DESCRIPTION` Suggests runs a formatter the hooks also provide (styler, style_pkg, black, autopep8, yapf): CI reformats every push and the hook reverts it. Either replace the CI formatter with a read-only check of the hook's formatter in a separate commit (`air format . --check` / `ruff format --check`, never auto-committing), or keep the CI formatter and drop the hook's formatter. Put this decision in commits of their own before the step-6 reformatting commit.
6. **Format once in its own commit.** The script intentionally does not run the first pass. Run it manually; it reformats the whole repo and produces a large diff that does not belong in the next feature commit.
    ```bash
    prek run --all-files
    ```
    - If the first run fails on lint findings, commit the formatter output alone first (`SKIP=jarl-check,ruff-check` on that commit), then fix or suppress the lint findings in a separate commit. The `--fix` / `--add-noqa` path is documented for ruff only; jarl and lintr findings need code edits or rule config.
    - If a hook cannot install in this environment (gitleaks behind a proxy, lintr without `Rscript`), commit with `SKIP=<hook-id>` and list the skipped hooks as not verified in the PR description. Never skip a hook that did install and then failed.

7. **Shell repos only (skip otherwise): give each entry point a Bats test.** Committed, executable entry-point scripts get a `test/<name>.bats` that loads `bats/bats-support/load` and `bats/bats-assert/load`. Extend or replace the generated `test/smoke.bats`; a placeholder only skips, it tests nothing. Templates, hooks and vendored copies whose tests live upstream are exempt; mark the exemption in the script itself with a comment such as `# bats-exempt: template, copied into target repos`, and for a vendored copy name the upstream tests (path or URL) in it. In CI, check out submodules (`actions/checkout` with `submodules: true`) and run `test/bats/bats-core/bin/bats test/`.

## Known issues

- ruff ≥ 0.16 enables 413 rules by default (up from 59), so the first `prek run --all-files` in an existing repo reports many findings; the setup script warns when it finds no ruff config. A rule config does not prevent this: the baseline `[tool.ruff.lint] extend-select = ["S"]` adds to the default. Never narrow it with `select`, which replaces the default and silently loses `UP`/`DTZ`/`B`. Instead, let `ruff check --fix` clear the fixable part in the formatting commit and record the rest with `ruff check --add-noqa`, or with `per-file-ignores` for whole directories.
- gitleaks is a `language: golang` hook. On the first commit prek downloads a Go toolchain (unless a system Go satisfies gitleaks' `go.mod`) and builds gitleaks (the build alone takes about 30 seconds); later commits use the cache. Behind a proxy that blocks `go.dev`, the install fails (see the `SKIP=` rule in step 6). Its `rev` comes from `prek update`, never a guessed pin.
- The token limit blocks every staged file over 20000 bytes (bytes / 4 approximates tokens; code and non-English text tokenize denser, so a file at the limit can count higher, which is why split parts target 4000 tokens), also one that was already over it before the hooks existed: the first edit to such a file forces the split. In an existing repo, list the offenders with `prek run check-file-tokens --all-files` before the first feature commit. To see which files are near the limit, `bash scripts/hooks/check-file-tokens.sh --report $(git ls-files)` lists every file over 4000 tokens with its count and exits 0. A generated file without a banner (for example a test snapshot) fails until it is marked `linguist-generated` in `.gitattributes`; the failure message says so.

Read `references/decisions.md` when you change a fragment, a pin or `setup-hooks.sh`, or when a hook behaves in a way these steps do not explain: it holds why each tool was chosen and the per-hook quirks (builtin base, ty, jarl, lintr, `.Rbuildignore`, venv cost, Bats pins and submodules).

## References

- `references/decisions.md` — the design decisions table and the maintainer-only known issues.
- `references/setup-hooks.sh` — detection, assembly, pinning, installation; run with `--help` for flags.
- `references/fragments/base-compat.yaml` — generic hooks, pre-commit compatible (pinned `v6.0.0`).
- `references/fragments/base-builtin.yaml` — same hooks as prek builtins, prek-only.
- `references/fragments/python.yaml` — ruff-check `--fix`, ruff-format, ty (pinned `v0.16.9`, `v0.0.84`, verified 2026-09-26).
- `references/fragments/r.yaml` — air-format, jarl-check, lintr on pre-push with no args (its scope is the repo's committed `.lintr`, written by setup-hooks.sh when none exists; pinned `0.11.0`, `0.6.0`, `v0.4.3.9032`; jarl verified 2026-10-01).
- `references/fragments/shell.yaml` — shellcheck `-S warning`, shfmt `-i 2 -ci --write` (pinned `v0.11.0.1-1`, `v3.14.1-1`, verified 2026-10-04).
- `references/fragments/bats.yaml` — Bats on pre-push over `test/*.bats` from the vendored `test/bats/bats-core` (submodule pins bats-core `v1.14.0`, bats-assert `v2.2.4`, bats-support `v0.3.0`, verified 2026-10-25).
- `references/fragments/file-tokens.yaml` — the 5000-token file limit as a local hook over staged text files; runs `scripts/hooks/check-file-tokens.sh`.
- `references/check-file-tokens.sh` — the token check and its split instructions; setup-hooks.sh copies it into the target repo. Tested by `test/check-file-tokens.bats`.
- `references/fragments/secrets.yaml` — gitleaks, always included; its `rev` comes from `prek update`.
