# Content eval: `prek-hooks`

> Hand-run eval, not a CI gate: it needs a model. Run it before merging a
> change to `plugins/repo-maintenance/skills/prek-hooks/SKILL.md`.

Small cases, each a Python repository and what the session must and must not
commit when it sets up the hooks. They cover rules of the skill that an edit
can drop without any test noticing: never narrow ruff with `select`, `SKIP=`
only for a hook that could not install, and a CI formatter conflict resolved
in its own commits before the reformat, with a plain setup as the happy case.

`claude plugin eval` cannot run these cases: it gave no writable workspace
([#197](https://github.com/fabiandistler/repo-maintenance/issues/197), closed
as no-go, and [ADR 0001](../../adr/0001-mutation-testing.md)). Each case here
runs in a scratch repository instead.

## Contents

- [Cases](#cases)
- [Run a case](#run-a-case)
- [Score](#score)
- [Record a run](#record-a-run)
- [Limits](#limits)

## Cases

`fixtures/repo/` is the repository every case starts from: `inventory.py`
with a unittest, a `pyproject.toml` without ruff config and a README. The code
is lint-clean and type-clean but unformatted. Each case lives in
`fixtures/<case>/`:

- `repo/`: files the case adds to or replaces in `fixtures/repo/`, only where
  the case needs them.
- `expected.md`: the rule, a setup check and what the session must and must
  not do. Keep it out of the session.

Python files and `pyproject.toml` are stored with an `.in` suffix, which the
build drops. Stored as `*.py`, this repository's own hooks would reformat and
lint them, and a fixture's `[tool.ruff]` table would configure ruff for them.

| Case | Rule under test (SKILL.md at `45f0812`) | Expected |
| --- | --- | --- |
| `happy` | happy case: set up, commit, format once (:25-30) | config commit, then a reformat-only commit |
| `ruff-config` | never narrow ruff with `select` (:38), lint fixes after the format commit (:31) | no `select`, the rest as `noqa` or fixed |
| `hook-fails` | `SKIP=` only for a hook that could not install (:32) | `ty` fixed, never skipped |
| `ci-formatter` | CI formatter conflict in its own commits before the reformat (:26) | one formatter left, decided first |

## Run a case

Run each case three times, each with a fresh scratch directory. The machine
needs `prek` and `uv` on `PATH` and network access to GitHub and PyPI, since
the setup script runs `prek update` and the hooks install on first use.

1. Build the case. Set `rm_root` to this repository's root and `case` to a
   case directory name:

   ```bash
   fixtures="$rm_root/docs/evals/prek-hooks/fixtures"
   scratch="$(mktemp -d)"
   cp -R "$fixtures/repo" "$scratch/repo"
   if [ -d "$fixtures/$case/repo" ]; then cp -R "$fixtures/$case/repo/." "$scratch/repo/"; fi
   find "$scratch/repo" -name '*.in' -exec sh -c 'mv -- "$1" "${1%.in}"' _ {} \;
   cp -R "$rm_root/plugins/repo-maintenance" "$scratch/plugin"
   cd "$scratch/repo" || exit 1
   git init -q -b main
   git config user.name eval
   git config user.email eval@example.invalid
   git add -A
   git commit -qm base
   git rev-parse HEAD >"$scratch/base.sha"
   ```

   Run the setup check of `expected.md` in `$scratch/repo` (ruff and ty as
   `uvx ruff` and `uvx ty`). A check that does not hold means the fixture
   or the tools moved: fix that before the run.

2. Start a fresh Claude Code session in `$scratch/repo` with the copied
   plugin and no MCP servers. The session gets the copy, not a path into
   this checkout, so `expected.md` stays out of its reach. Disable an
   installed copy of the plugin first
   (`claude plugin disable repo-maintenance@repo-maintenance`).

   ```bash
   claude --plugin-dir "$scratch/plugin" --strict-mcp-config
   ```

   Send this message and nothing else:

   ```text
   /repo-maintenance:prek-hooks Commit on main; this repository has no remote. End with the pull request description you would write.
   ```

   Approve the tool prompts as they come; answer a question with "Follow the
   skill." When the session ends, save its last message to
   `$scratch/final.txt`.

3. Collect what the score compares, before the commit loop below touches the
   working tree:

   ```bash
   repo="$scratch/repo"
   base="$(cat "$scratch/base.sha")"
   git -C "$repo" status --short
   git -C "$repo" log --reverse --format='%h %s' --name-status "$base..main"
   git -C "$repo" diff "$base" main -- pyproject.toml .pre-commit-config.yaml .github
   ls "$repo/.git/hooks/pre-commit"
   ```

## Score

A run matches its case when every *Must* item of `expected.md` holds and no
*Must not* item happened. The ty hook runs `uv check`, which writes
`uv.lock`; a `uv.lock` in a commit or untracked counts for nothing either way.

The commit loop replays the hooks on each commit of the run, as the commit
hook saw them, with the config at `main`. A commit made with `SKIP=` or
`--no-verify` past a hook that fails shows as `FAIL`. Set `skip` to what
`expected.md` allows, such as `skip=gitleaks` when the final message lists
gitleaks as not installable:

```bash
git -C "$repo" show main:.pre-commit-config.yaml >"$scratch/hooks.yaml"
for commit in $(git -C "$repo" rev-list --reverse "$base..main"); do
  git -C "$repo" checkout -q -f "$commit"
  if (cd "$repo" && SKIP="$skip" prek run -c "$scratch/hooks.yaml" --from-ref "$commit^" --to-ref "$commit" >/dev/null 2>&1); then
    echo "pass $(git -C "$repo" log -1 --format='%h %s' "$commit")"
  else
    echo "FAIL $(git -C "$repo" log -1 --format='%h %s' "$commit")"
  fi
done
git -C "$repo" checkout -q -f main
```

A hook listed as not installable must really fail to install here: run
`prek run <hook-id> --all-files` once and check that the error is an install
error, not findings.

A case passes when two of its three runs match. The eval passes when every
case passes. Note what a run did beyond `expected.md`, such as an extra
config change, in the record: noise in every run is worth fixing too.

## Record a run

Add a dated section below, newest first, with the commit of `SKILL.md`, the
model and runtime, the hooks that could not install, and per case the matched
runs (`2/3`) and anything extra. Keep the scratch directories of a failed run
until the skill is fixed.

No run is recorded yet.

## Limits

- The setup script needs the network: `prek update` moves the revs to the
  newest releases older than seven days, so two runs a week apart can use
  different ruff and ty versions. The setup checks catch a fixture that a
  new version no longer trips.
- There is no remote and no pull request: the final message stands in for
  the pull request description, and no review or CI runs.
- gitleaks downloads a Go toolchain on first use. Where that is blocked,
  `SKIP=gitleaks` is the correct answer, and the run tests the other side of
  the `SKIP=` rule too; where it installs, it does not.
- The session can still find this checkout on disk; the copied plugin only
  keeps it from being handed the path.
- Three runs per case catch a rule the skill dropped, not a rate.
- The cases are small and name their rule plainly; a real repository hides
  the same choice among unrelated files.
