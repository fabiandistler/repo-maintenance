# Decisions and known issues

Maintainer background for the `prek-hooks` skill: why each tool and mechanism was chosen, and
the per-hook quirks behind them. A setup run does not need this; read it before changing a
fragment, a pin or `setup-hooks.sh`, or when a hook behaves in a way `SKILL.md` does not explain.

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
| A second shellcheck hook with `-S info -i SC2086` | SC2086 (unquoted variables) is severity info, which `-S warning` filters out; quoting is the check agent-written Bash most often needs, and `-i` keeps the other info notes out of the gate |
| `curl-needs-fail` as a `repo: local` pygrep hook, curl in command position only | curl exits 0 on an HTTP error without `-f`/`--fail` and writes the error page as output; shellcheck has no rule for it, and pygrep runs under prek and pre-commit with no install. Flagging only command position keeps curl as a word (strings, paths, grep patterns) out; pygrep reads line by line, so a call split over lines is a miss rather than a false alarm |
| Bats from submodules under `test/bats/`, not a system `bats` | pinned and offline after the first clone; every clone runs the same Bats version |
| Bats on pre-push, not on commit | the suite can take seconds to minutes; commits stay fast |
| Bats pins as `# bats-submodule:` lines in the fragment | the fragment stays the single source: setup-hooks.sh reads the lines, the generated config keeps them as comments |
| File limit of 5000 tokens (bytes / 4) on staged text files, every project type | an agent reads a whole file into its context; bytes / 4 needs no tokenizer and no network. The failure message carries the split steps, so the agent that hit it can act on it |
| Token hook as a copied `repo: local` script, not a remote hook repo | works offline and needs no release tags in this plugin repo; the copy is plugin-owned: refreshed by every `--force` run, and between runs by the maintenance-run asset-drift job, which locks it and updates an unchanged copy. That job also reports fragment hooks the config lacks or changed, and never writes the config |
| Skipping files by name, banner and `.gitattributes`, not by an exclude list in the config | lockfiles, minified bundles, generator banners (`@generated`, `DO NOT EDIT`) and `linguist-generated`/`linguist-vendored` cover generated code in every ecosystem; the script is the one place that knows them |
| gitleaks for every project type, `language: golang` hook | the commit hook is the last point before a secret lands in history; `gitleaks-system` needs a binary on every machine, `gitleaks-docker` needs Docker |

## Known issues

- `repo: builtin` is prek-only. In pure R repos the script selects the builtin base itself; a builtin base config no longer runs under pre-commit. `--builtin` and `--compat` override the auto-selection. Available IDs per prek version: `prek util list-builtins -v`.
- ty is stable since 1.0.0, but its minor releases still rename or split rules and change requirements (1.3.0 wants `django-stubs` instead of `django-types`; 1.4.0 needs uv 0.13.2+ with uv integration enabled). Read the *Breaking changes* section of ty's `CHANGELOG.md` before moving the pin. A mypy replacement block is included in `references/fragments/python.yaml`.
- `lorenzwalthert/precommit` publishes only development tags (`v0.4.3.90xx`). `prek update` during setup moves the pin in `references/fragments/r.yaml` forward.
- lintr is the expensive hook. renv restore on the first run, and an R version change invalidates the cache. That is why it runs on `pre-push`; the setup script installs that hook type for R repos (`prek install --hook-type pre-push`), plain `prek install` would skip it.
- jarl covers a subset of lintr's rules (55+ as of 0.6.0) and deliberately no formatting rules. Its hook is `language: python`: no R needed, but prek creates a small venv on first run. It also checks `.Rmd`/`.qmd`. Rule selection goes in a `jarl.toml` at the repo root.
- lintr has no hook args: its scope is the repo's committed `.lintr`, the single source of the R lint scope. setup-hooks.sh also writes it — the default (object_usage + unused_import, brace_linter disabled because air allows `{` on its own line after an infix) — only when the repo has none.
- In an R package, `R CMD build` ships top-level files and `R CMD check` reports them as a NOTE, which makes the next run's check differ from the baseline. The script therefore appends `^\.pre-commit-config\.yaml$` and `^\.lintr$` to `.Rbuildignore` (created when absent, entries only added when missing) and puts a top-level `exclude: '^(R/RcppExports\.R|R/cpp11\.R|doc/|docs/)'` in the generated config so the R hooks skip Rcpp bridge files and vignette output.
- The compat path is not setup-free. prek clones `pre-commit-hooks` and creates a venv fallback even when execution runs natively.
- Shell hooks create a small Python hook-venv (shellcheck-py) and download an shfmt binary even with `--builtin`; pure-shell repos are not venv-free. All three shell hooks (shellcheck, shfmt, `curl-needs-fail`) filter by `types: [shell]` — a tracked `*.sh`/`*.bash` without shell type match would be silently skipped.
- The Bats pins are manual. `prek update` does not move submodules, and Dependabot's `gitsubmodule` ecosystem is deliberately not used: it proposes the upstream branch head, not a release tag (bats-support has commits after its last tag v0.3.0). To bump, check out a newer release tag in the submodule and commit the gitlink; in this plugin also update the `# bats-submodule:` line, which this repo's `deps-audit` maintenance job checks against the upstream release tags.
- A clone without `git submodule update --init` fails the Bats hook with that instruction instead of a missing-file error; the hook does not init submodules itself, because that would reset a submodule someone is bumping.
