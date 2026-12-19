# deps-audit - 2026-12-19

## Tooling coverage

`scripts/maintenance-scan.sh deps-audit` exits 0, prints `[skipped]` (no DESCRIPTION,
pyproject.toml or requirements.txt) and reports Renovate/Dependabot as configured and working
(no `[finding] Dependabot:` line). That means the tools do not cover the packages. It does not
mean nothing was found. As in earlier runs, the audit covers the catalog's analogue:

- the SHA-pinned actions in `plugins/repo-maintenance/assets/ci/*.yml` and `.github/workflows/`
- the tool versions the shipped gates install with `uvx`
- the zizmor `version` input
- the tool pins in `scripts/maintenance-baseline.sh`
- the vendored Bats tags

Latest tags were read with `git ls-remote --tags --refs` and PyPI release dates from the PyPI JSON
API. Changes were read from `git log`/`git diff` on a blobless clone (r-lib/actions), ruff's
`CHANGELOG.md` at `0.17.8` and prek's `CHANGELOG.md` at `v0.6.1`. None of the available tools has
an advisory source for GitHub Actions, so this report claims no advisory finding.

`issue_comment` one-off check: the grep matches `.github/workflows/issue-triage.yml`, but only in
the comment at line 16 explaining that the trigger was dropped. No workflow uses the trigger.

The baseline is `8/8 passed` in this session.

## Pinned versions vs. latest release

| Item | Pinned | Latest | Status |
|---|---|---|---|
| actions/checkout | v7.0.1 | v7.0.1 | current |
| actions/upload-artifact | v7.0.2 | v7.0.2 | current |
| astral-sh/setup-uv | v10.4.2 | v10.4.2 | current (finding 1 of 2026-12-05 landed) |
| gitleaks/gitleaks-action | v3.0.0 | v3.0.0 | current |
| gitleaks binary (`assets/ci/azure-maintenance-gate.yml:33`) | 8.30.1 | v8.30.1 | current |
| zizmorcore/zizmor-action | v0.9.2 | v0.9.2 | current (finding 2 of 2026-12-05 landed) |
| zizmor `version` input and `ZIZMOR` | 1.33.1 | 1.33.1 | current (finding 3 of 2026-12-05 landed) |
| r-lib/actions (`assets/ci/github-maintenance-gate.yml:110,112`) | v2.14.0 | v2.14.1 (2026-12-14) | 1 patch behind |
| ruff in the gates (`assets/ci/github-maintenance-gate.yml:99`, `assets/ci/azure-maintenance-gate.yml:56`) and the prek-hooks python fragment | 0.16.9 | 0.17.8 (0.17.7 is the newest release at least 7 days old) | 1 minor behind |
| bandit in the gates | 1.9.4 | 1.9.4 | current |
| license-audit (`assets/ci/github-licenses.yml`) | 1.0.0 | 1.0.0 | current |
| `PREK` (`scripts/maintenance-baseline.sh:15`) | 0.5.5 | 0.6.1 (2026-12-07) | 1 minor behind |
| `ACTIONLINT_PY` | 1.7.12.25 | 1.7.12.25 | current |
| `PYTEST` | 8.4.2 | 9.2.0 | pinned on purpose to the #333 reproduction; not a finding |
| anthropics/claude-code-action (`.github/workflows/` only) | v1.0.296 | v1.0.298 | Dependabot's (7-day cooldown) |
| fabiandistler/agents factory callers | 921a699 (2026-12-16) | main bb63f45 | shared pin, bumped by hand (AGENTS.md); the session cannot read that repository's API, so the distance is not measured |
| bats-core / bats-support / bats-assert | v1.14.0 / v0.3.0 / v2.2.4 | same | current, `# bats-submodule:` lines match |

The hook revs in `.pre-commit-config.yaml` move with `prek update --cooldown-days 7` and are
not audited here.

## Findings

### 1. Shipped gates pin ruff 0.16.9 while setup-hooks moves the ruff hook to 0.17.x

- Where: `plugins/repo-maintenance/assets/ci/github-maintenance-gate.yml:99`,
  `plugins/repo-maintenance/assets/ci/azure-maintenance-gate.yml:56`,
  `plugins/repo-maintenance/skills/prek-hooks/references/fragments/python.yaml:8`, and the
  `v0.16.9` in `plugins/repo-maintenance/skills/prek-hooks/SKILL.md:50`.
- Evidence: the gate header (lines 13-15) pins ruff "to the rev of the ruff-pre-commit hook in
  prek-hooks' python fragment, so gate and hook agree" (#263). But `setup-hooks.sh:391` runs
  `prek update --cooldown-days 7` right after copying the fragment, so a set-up target repo's hook
  moves to the newest ruff at least 7 days old (0.17.7 today). The gate stays on 0.16.9. This
  repo shows the disagreement: its hook runs ruff 0.17.3 and passes, while
  `uvx ruff@0.16.9 check .` reports 4 errors on the same tree: `I001` in
  `assets/maintenance-new-deps.py:37`, `assets/maintenance-python-eol.py:43`,
  `tests/stub_uvx.py:12`, and `DTZ011` in `assets/maintenance-runs.py:194`.
  `uvx ruff@0.17.7 check .` passes. A target repo whose code the 0.17 hook formats can
  therefore fail the gate's ruff step.
- Breaking-change risk of 0.17: ruff `CHANGELOG.md`, 0.17.0 (2026-10-09), *Breaking changes*.
  The default Python version moves from 3.10 to 3.11 when none is configured. The default rule
  set drops `DTZ001/005/006/007/011/012/901` and adds `F406` (a syntax error). `ICN001` gains
  `datetime as dt`. Dummy-variable names accept Unicode. The CLI shows unsafe fixes. ruff-lsp
  support is removed. No 0.17.1-0.17.7 section has a *Breaking changes* heading. For a gate
  running `ruff check .` this means one new default rule that only matches invalid code, and
  fewer DTZ findings.
- Decision: `upgrade now`, as a product change (gate contents), not in a maintenance PR. Move
  both gates and the fragment to one release, 0.17.7 (2026-12-10), the newest release at least
  7 days old. ruff-pre-commit `v0.17.7` = `38633d9dcfcefeec97cfd6ca7d3466f08dd696d4`. The pin
  still falls behind the hook after each ruff minor release. Whether the gate should read its
  version from the target repo's own hook rev is a separate product decision.

### 2. r-lib/actions v2.14.0 -> v2.14.1 (`assets/ci/github-maintenance-gate.yml:110,112`)

- Evidence: `git log v2.14.0..v2.14.1` (8 commits). It adds an `install-macos-utils` input to
  setup-r (default `"auto"`, which installs Homebrew tools on arm64 macOS only) and fixes Rtools
  URL resolution (#1122), Codecov failure handling (#1123) and download error messages (#1116).
  It also brings npm updates. `git diff v2.14.0 v2.14.1 -- setup-r/action.yml` only adds the
  new input. setup-r-dependencies is not in the diff stat.
- Breaking-change risk: none for the gate. Its `r-lint` job runs on `ubuntu-latest`, where
  neither the macOS input nor the Rtools fix applies, and it passes no setup-r input.
- Call sites: the two lines above. Dependabot does not read `assets/ci/` (MAINTENANCE.md).
- Decision: `upgrade now`, as a product change, ideally in the same PR as finding 1. Pin:
  v2.14.1 = `1e03434f9fdf4224c0fdecbfa86c12cc9505979a` (2026-12-14).

### 3. prek 0.5.5 -> 0.6.1 (`scripts/maintenance-baseline.sh:15`)

- Evidence: prek `CHANGELOG.md`, 0.6.0 (2026-12-01), *Breaking changes*. `prek run <hooks>
  --hook-stage <stage>` exits 1 when no named hook matches the stage. `prek update --repo` fails
  on an unknown repo. When `SSL_CERT_FILE`/`SSL_CERT_DIR` is non-empty, prek trusts only those
  CAs. 0.6.1 (2026-12-07) is a bug-fix release. The pin also feeds the `hooks` steps of
  `implementer.yml` and `conflict-merge.yml`, which read `PREK=` from the script.
- Breaking-change risk: low. `git grep -n -e '--hook-stage' -e 'prek update --repo'` finds no
  `--repo` call. It finds `prek run bats --hook-stage pre-push` in `test/setup-hooks.bats:259,
  284,312`. The `bats` hook is staged for `pre-push`, so the new exit-1 rule does not apply.
  `uv run ... --with prek==0.6.1 -- test/bats/bats-core/bin/bats test/` gives 279/279 `ok`, the
  same as the baseline's 0.5.5. That run had `SSL_CERT_FILE` set to the session proxy's bundle.
  A full `prek@0.6.1 run --all-files` could not be compared here: the session proxy blocks
  `go.dev`, so the Go toolchain for the shfmt hook does not download. That is a limit of this
  environment, not a prek finding. The CI `hooks` job is the real check.
- Decision: `upgrade now` in a normal PR. Its `maintenance-gate` hooks and baseline jobs
  verify the bump.

## Not done

No versions bumped (job rule). No code, test or gate contents changed. claude-code-action stays
with Dependabot. The factory caller pin is bumped by hand in one PR per AGENTS.md, and this run
files no issue for it.
