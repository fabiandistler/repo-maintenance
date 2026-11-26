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

All paths in this skill are relative to `${CLAUDE_PLUGIN_ROOT}/skills/prek-hooks/`.

## When to use

- A Python repo, an R repo, a shell repo, or a mixed repo needs Git hooks from scratch.
- An existing `.pre-commit-config.yaml` should be rebuilt from pinned fragments after drift.
- Commits need formatting and linting on every commit: ruff and ty for Python, air and jarl for R (lintr on push), shellcheck and shfmt for shell (Bats tests on push), plus generic whitespace and file checks, gitleaks secret scanning and a 5000-token file limit for every project type.
- A pure R repo should avoid a Python virtualenv just for whitespace checks.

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
5. **Resolve a CI formatter conflict.** The setup script warns when `.github/workflows/`, the `Makefile`, or R `DESCRIPTION` Suggests runs a formatter the hooks also provide (styler, style_pkg, black, autopep8, yapf): CI reformats every push and the hook reverts it. Either replace the CI formatter with a read-only check of the hook's formatter in a separate commit (`air format . --check` / `ruff format --check`, never auto-committing), or keep the CI formatter and drop the hook's formatter.
6. **Format once in its own commit.** The script intentionally does not run the first pass. Run it manually; it reformats the whole repo and produces a large diff that does not belong in the next feature commit.
    ```bash
    prek run --all-files
    ```
    - If the first run fails on lint findings, commit the formatter output alone first (`SKIP=jarl-check,ruff-check` on that commit), then fix or suppress the lint findings in a separate commit. The `--fix` / `--add-noqa` path is documented for ruff only; jarl and lintr findings need code edits or rule config.
    - If a hook cannot install in this environment (gitleaks behind a proxy, lintr without `Rscript`), commit with `SKIP=<hook-id>` and list the skipped hooks as not verified in the PR description. Never skip a hook that did install and then failed.

7. **Shell repo: give each entry point a Bats test.** Committed, executable entry-point scripts get a `test/<name>.bats` that loads `bats/bats-support/load` and `bats/bats-assert/load`. Extend or replace the generated `test/smoke.bats`; a placeholder only skips, it tests nothing. Templates, hooks and vendored copies whose tests live upstream are exempt; mark the exemption in the script itself with a comment such as `# bats-exempt: template, copied into target repos`, and for a vendored copy name the upstream tests (path or URL) in it. In CI, check out submodules (`actions/checkout` with `submodules: true`) and run `test/bats/bats-core/bin/bats test/`.

## Decisions

| Decision | Reason |
|---|---|
| air for R formatting, not styler | air is a binary and needs neither R nor `renv`; the styler path via `lorenzwalthert/precommit` runs through a renv environment |
| jarl on commit, lintr on pre-push | jarl is a Rust binary and lints in milliseconds without R; lintr still covers the rules jarl lacks (semantic analysis, e.g. unreachable code) |
| ruff-check before ruff-format | `--fix` results still get formatted |
| ty as typechecker, not mypy | uv-native and fast |
| Base auto-selected by the script | pure R repo → builtin, everything else → compat; the script decides so the two entry points cannot diverge |
| shellcheck-py, not koalaman hook | the official koalaman hook is `language: docker_image` and requires Docker on every machine |
| scop/shfmt prebuilt id, flags `-S warning` / `-i 2 -ci` | `-S warning` gates on real problems, not style notes; `args` must repeat `--write` since it replaces the hook default |
| Bats from submodules under `test/bats/`, not a system `bats` | pinned and offline after the first clone; every clone runs the same Bats version |
| Bats on pre-push, not on commit | the suite can take seconds to minutes; commits stay fast |
| Bats pins as `# bats-submodule:` lines in the fragment | the fragment stays the single source: setup-hooks.sh reads the lines, the generated config keeps them as comments |
| File limit of 5000 tokens (bytes / 4) on staged text files, every project type | an agent reads a whole file into its context; bytes / 4 needs no tokenizer and no network. The failure message carries the split steps, so the agent that hit it can act on it |
| Token hook as a copied `repo: local` script, not a remote hook repo | works offline and needs no release tags in this plugin repo; the copy is plugin-owned: refreshed by every `--force` run, and between runs by the maintenance-run asset-drift job, which locks it and updates an unchanged copy. That job also reports fragment hooks the config lacks or changed, and never writes the config |
| Skipping files by name, banner and `.gitattributes`, not by an exclude list in the config | lockfiles, minified bundles, generator banners (`@generated`, `DO NOT EDIT`) and `linguist-generated`/`linguist-vendored` cover generated code in every ecosystem; the script is the one place that knows them |
| gitleaks for every project type, `language: golang` hook | the commit hook is the last point before a secret lands in history; `gitleaks-system` needs a binary on every machine, `gitleaks-docker` needs Docker |

## Known issues

- `repo: builtin` is prek-only. In pure R repos the script selects the builtin base itself; a builtin base config no longer runs under pre-commit. `--builtin` and `--compat` override the auto-selection. Available IDs per prek version: `prek util list-builtins -v`.
- ty is at 0.0.x. Breaking changes between patch versions are expected. A mypy replacement block is included in `references/fragments/python.yaml`.
- `lorenzwalthert/precommit` publishes only development tags (`v0.4.3.90xx`). The pin is the newest one as of 2026-09-26; `prek update` during setup moves it forward.
- ruff ≥ 0.16 enables 413 rules by default (up from 59), so the first `prek run --all-files` in an existing repo reports many findings; the setup script warns when it finds no ruff config. A rule config does not prevent this: the baseline `[tool.ruff.lint] extend-select = ["S"]` adds to the default. Never narrow it with `select`, which replaces the default and silently loses `UP`/`DTZ`/`B`. Instead, let `ruff check --fix` clear the fixable part in the formatting commit and record the rest with `ruff check --add-noqa`, or with `per-file-ignores` for whole directories.
- gitleaks is a `language: golang` hook. On the first commit prek downloads a Go toolchain (unless a system Go satisfies gitleaks' `go.mod`) and builds gitleaks (the build alone takes about 30 seconds); later commits use the cache. Behind a proxy that blocks `go.dev`, the install fails. Its `rev` comes from `prek update`, never a guessed pin.
- lintr is the expensive hook. renv restore on the first run, and an R version change invalidates the cache. That is why it runs on `pre-push`; the setup script installs that hook type for R repos (`prek install --hook-type pre-push`), plain `prek install` would skip it.
- jarl covers a subset of lintr's rules (55+ as of 0.6.0) and deliberately no formatting rules. Its hook is `language: python`: no R needed, but prek creates a small venv on first run. It also checks `.Rmd`/`.qmd`. Rule selection goes in a `jarl.toml` at the repo root.
- lintr has no hook args: its scope is the repo's committed `.lintr`, the single source of the R lint scope. setup-hooks.sh also writes it — the default (object_usage + unused_import, brace_linter disabled because air allows `{` on its own line after an infix) — only when the repo has none.
- In an R package, `R CMD build` ships top-level files and `R CMD check` reports them as a NOTE, which makes the next run's check differ from the baseline. The script therefore appends `^\.pre-commit-config\.yaml$` and `^\.lintr$` to `.Rbuildignore` (created when absent, entries only added when missing) and puts a top-level `exclude: '^(R/RcppExports\.R|R/cpp11\.R|doc/|docs/)'` in the generated config so the R hooks skip Rcpp bridge files and vignette output.
- The compat path is not setup-free. prek clones `pre-commit-hooks` and creates a venv fallback even when execution runs natively.
- Shell hooks create a small Python hook-venv (shellcheck-py) and download an shfmt binary even with `--builtin`; pure-shell repos are not venv-free. Both hooks filter by `types: [shell]` upstream — a tracked `*.sh`/`*.bash` without shell type match would be silently skipped.
- The Bats pins are manual. `prek update` does not move submodules, and Dependabot's `gitsubmodule` ecosystem is deliberately not used: it proposes the upstream branch head, not a release tag (bats-support has commits after its last tag v0.3.0). To bump, check out a newer release tag in the submodule and commit the gitlink; in this plugin also update the `# bats-submodule:` line, which this repo's `deps-audit` maintenance job checks against the upstream release tags.
- A clone without `git submodule update --init` fails the Bats hook with that instruction instead of a missing-file error; the hook does not init submodules itself, because that would reset a submodule someone is bumping.
- CI can format against the hooks. A workflow, Makefile target or DESCRIPTION Suggests entry that formats (styler, style_pkg, black, autopep8, yapf) rewrites every push into a style the hook reverts; the setup script warns when it detects one. The step-5 decision — replace the CI formatter with a read-only hook check, or keep the CI formatter and drop the hook's — belongs in commits of their own before the step-6 reformatting commit.

- The token limit blocks every staged file over 20000 bytes, also one that was already over it before the hooks existed: the first edit to such a file forces the split. In an existing repo, list the offenders with `prek run check-file-tokens --all-files` before the first feature commit. To see which files are near the limit, `bash scripts/hooks/check-file-tokens.sh --report $(git ls-files)` lists every file over 4000 tokens with its count and exits 0.
- bytes / 4 approximates tokens. Code and non-English text tokenize denser, so the real count of a file at the limit can be higher; the 4000-token target for split parts leaves headroom.
- A generated file without a banner (for example a test snapshot) fails until it is marked `linguist-generated` in `.gitattributes`. The failure message says so.

## References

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
