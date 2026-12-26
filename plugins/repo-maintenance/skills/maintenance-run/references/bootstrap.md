# Bootstrap (only if MAINTENANCE.md is missing)

Precondition 2 of `SKILL.md` sends a run here.

Branch `maintenance/init-<YYYY-MM-DD>`, one PR, then stop. Catalog setup is not a maintenance run.
Open it with the PR command from step 5 of `SKILL.md`.

Copy the catalog, the scanner with its helper scripts, and the CI gates the repo is missing.
The asset list, with each asset's target path and the repo facts it applies to (CI system,
`DESCRIPTION`, `pyproject.toml`, `requirements.txt`, `uv.lock`, `.python-version`), lives in
one place: the plugin's `maintenance-assets.py` (with its `maintenance_assets` package). Pass the repo's CI system, `github` (GitHub
Actions), `azure` (Azure Pipelines) or `none`, and check the dry run first:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" copy --ci github --dry-run
python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" copy --ci github
```

Where the plugin cannot tell its own commit (a synced plugin has no `.git`), it exits 2 and
says how to pass `--plugin-sha`.

It never overwrites an existing file: a gate the repo already has is printed as `kept`. It
records each copy in `maintenance/assets.lock` (path, source, plugin commit, SHA-256; for
the CI workflows pin-normalized, since the repo's Dependabot owns the action pins), which
the `asset-drift` job compares against later plugin versions; commit the lock with the copies.
Git hooks and the Dependabot config are not in that list; their own scripts write them:

- Git hooks -> skip if the repo already has `.pre-commit-config.yaml` or `prek.toml`, or if
  the user sets up hooks via the standalone prek-hooks skill in a separate PR (bootstrap and
  standalone run would otherwise fight over one hook config). List the skip reason in the PR
  body. Otherwise run
  `"${CLAUDE_PLUGIN_ROOT}/skills/prek-hooks/references/setup-hooks.sh" --no-install`
  (the prek-hooks skill). It writes `.pre-commit-config.yaml` from fragments, gitleaks and the
  5000-token file limit included, and stages the limit's script `scripts/hooks/check-file-tokens.sh`;
  in a shell repo it also stages the Bats submodules under `test/bats/` for the pre-push hook,
  plus `test/smoke.bats` when the repo has no `test/*.bats` yet.
  `--no-install` keeps the new hooks out of the bootstrap commit; installing them is the repo
  owner's call. Never pass `--force`. Also never pass `--builtin` or `--compat`: the script
  auto-selects the builtin base for pure R repos and compat otherwise. Branch on the exit code from its `--help`: an existing
  hook config counts as an existing gate; a missing `prek` or no detected language means no
  hook config, listed as such in the PR. Do not run `prek run --all-files`: reformatting the
  repo is not part of the bootstrap PR.
- Dependabot (GitHub only) -> skip if the repo is configured for Renovate (`renovate.json` or
  another Renovate config file), and list the skip reason in the PR body. Otherwise run
  `"${CLAUDE_PLUGIN_ROOT}/skills/maintenance-run/references/setup-dependabot.sh"`. The gate's
  actions are SHA-pinned, and Dependabot is what moves those pins. The script writes
  `.github/dependabot.yml` for the actions and the package ecosystems it finds at the repo root,
  the hook revs of the `.pre-commit-config.yaml` from the step above included, or appends the
  missing entries to an existing config. Branch on the exit code from its `--help`: on exit 4 it wrote nothing and printed the entries; put them in the PR description
  for the owner to add.

List in the PR description which gates already existed and were therefore left untouched.

The GitHub gate runs zizmor over the whole repo, and its `unpinned-uses` audit fails every
action ref that is a tag or a branch. Pin the actions of the repo's existing workflows to commit
SHAs, with the zizmor version the gate pins. The fix looks up each tag through the GitHub API, so
it needs the token; without one it pins nothing, and the tag refs go into the PR description as
not pinned. `--exclude-newer-package zizmor=false` exempts that pin from a uv cooldown
(`exclude-newer`) in the user's `uv.toml`, which would otherwise hide a zizmor release younger
than the cooldown; keep it on every zizmor call below and do not swap the version by hand.

```bash
v="$(sed -n 's/^[[:space:]]*version:[[:space:]]*\([0-9][0-9.]*\).*/\1/p' .github/workflows/maintenance-gate.yml)"
GH_TOKEN="$(gh auth token)" uvx --exclude-newer-package zizmor=false "zizmor@${v:?}" \
  --no-online-audits --min-severity=high --fix=unsafe-only .github/workflows/
git diff -U0 -- .github/workflows/ | grep -E '^[-+][^-+]' | grep -vE '^[-+][[:space:]]*(-[[:space:]]+)?uses:'
```

Each pin becomes `<action>@<commit SHA> # <tag>`, and Dependabot moves it from then on. The
last command must print nothing. If it prints a line, the fix changed more than `uses:` refs:
undo it with `git checkout -- .github/workflows/` and list the tag refs in the PR description
instead.

Only after that check, fix zizmor's `artipacked` finding (the check above reverts every
workflow change that is not a `uses:` line, so running this first would cost the pins):

```bash
"${CLAUDE_PLUGIN_ROOT}/skills/maintenance-run/references/fix-artipacked.sh"
```

It sets `persist-credentials: false` on each `actions/checkout` step, so the token checkout
leaves in `.git/config` cannot leak through an uploaded artifact. A job whose later steps use
those credentials (`git push` and other remote git commands, a commit or push action,
`pkgdown::deploy_to_branch`) keeps its checkout as it is; copy the script's `Kept:` lines into
the PR description for the owner. The r-lib pkgdown template's deploy action pushes with its
own token, so its checkout is fixed. Exit 5 means there was nothing to change.

Then run zizmor as the gate does and list its findings in the PR description. Its online audits
need the token too:

```bash
GH_TOKEN="$(gh auth token)" uvx --exclude-newer-package zizmor=false "zizmor@${v}" --persona=regular --min-severity=medium .
```

Without a token, zizmor runs offline and says so in a WARN line ("running in offline mode");
behind the session proxy, the online audits fail with HTTP 401 and zizmor aborts with no
findings. In either case, run with `--offline` and note in the PR description that online
audits were skipped locally; the CI gate runs them with the workflow token.

```bash
uvx --exclude-newer-package zizmor=false "zizmor@${v}" --offline --persona=regular --min-severity=medium .
```

An `unpinned-uses` finding that is left names a ref the fix could not resolve, such as a tag
that does not exist: list it as not pinned, with that reason, and leave the ref as it is. An
`artipacked` finding that is left is a checkout the script kept: list it with its reason. The
fixes for the other findings (`excessive-permissions`, `template-injection`, ...) change what
the workflow does; they are for the repo owner, not for the bootstrap PR.

The same applies to ruff: the gate runs `ruff check .` with ruff's default rule set (no
`--select`, so the repo's own `[tool.ruff]` config and ignores apply). Run the gate's
`uvx ruff@<version> check .` and `uvx bandit@<version> -r . -q` lines, with the versions the
gate pins, before opening the PR and list the findings in the PR description.
Fixing them is not part of the bootstrap PR.

In a repo with a `uv.lock`, the `maintenance-licenses` gate checks every runtime dependency,
so a GPL or AGPL dependency that is already there fails the next PR that touches
`pyproject.toml` or `uv.lock`. Run the gate's two commands, with the license-audit version the
gate pins, before opening the PR:

```bash
uv sync --locked --no-default-groups --no-install-project
uvx license-audit@<version> --policy weak-copyleft check --no-fail-on-unknown
```

List the packages it fails on, and the packages it reports with an unknown license, in the PR
description. Removing or replacing them is not part of the bootstrap PR.

The same gate runs deptry in that environment, so a missing or unused dependency that is
already there fails the next such PR too. Run its command, with the deptry version the gate
pins, after the `uv sync` above:

```bash
uv run --no-sync --with deptry==<version> deptry .
```

List its DEP001, DEP002, DEP004 and DEP005 findings in the PR description. Its DEP003
(transitive) findings are only warnings in the gate, so leave them out. Declaring, removing or
ignoring the others in `[tool.deptry]` is not part of the bootstrap PR.

In an R package (the repo has a `DESCRIPTION`), read `bootstrap-r.md` and do
both of its steps before opening the PR: list the pre-existing findings of the gate's `lintr` step, and
add the bootstrap's own files to `.Rbuildignore`.
