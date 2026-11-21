# deps-audit - 2026-11-21

## Tooling coverage

`scripts/maintenance-scan.sh deps-audit` prints `[skipped]` (no DESCRIPTION, pyproject.toml or
requirements.txt) and reports Renovate/Dependabot as configured, with no `[finding] Dependabot:`
line. That is "no tooling coverage" for packages, not "nothing found". The audit covers the
catalog's analogue: the SHA-pinned actions in `plugins/repo-maintenance/assets/ci/*.yml` and
`.github/workflows/`, the zizmor `version` input, and the vendored Bats tags. Latest tags were read
with `git ls-remote --tags --refs`, and changes with `git log <pinned>..<latest>` plus the
`action.yml` diff on a blobless clone. None of the available tools has an advisory source for
GitHub Actions, so the report claims no advisory finding.

`issue_comment` one-off check: the grep matches `.github/workflows/issue-triage.yml`, but only in
a comment explaining that the trigger was dropped (`be42b24`). Its `on:` holds `issues` and
`workflow_dispatch`, so no workflow uses the trigger.

## Pinned versions vs. latest tag

| Item | Pinned | Latest tag | Status |
|---|---|---|---|
| actions/checkout | v7.0.1 | v7.0.1 | current |
| actions/upload-artifact | v7.0.2 | v7.0.2 | current |
| gitleaks/gitleaks-action | v3.0.0 | v3.0.0 | current |
| r-lib/actions | v2.14.0 | v2.14.0 | current |
| astral-sh/setup-uv (`assets/ci/github-deps-audit.yml:35`, `assets/ci/github-maintenance-gate.yml:88`) | v10.3.3 | v10.4.0 | 1 minor behind |
| zizmorcore/zizmor-action | v0.8.1 | v0.8.1 | current |
| zizmor `version` input (`assets/ci/github-maintenance-gate.yml:42`) | 1.32.0 | 1.32.0 | current |
| anthropics/claude-code-action (`.github/workflows/` only) | v1.0.275 | v1.0.286 | Dependabot's (bumped 2026-11-20, 7-day cooldown) |
| fabiandistler/agents factory callers | 8afe860 | - | shared pin, bumped by hand (AGENTS.md) |
| bats-core | v1.14.0 | v1.14.0 | current |
| bats-support | v0.3.0 | v0.3.0 | current |
| bats-assert | v2.2.4 | v2.2.4 | current |

All three findings of the 2026-11-06 report have landed on `main`: setup-uv v10.3.3,
zizmor-action v0.8.1, and zizmor 1.32.0, which `scripts/maintenance-baseline.sh` also runs.

## Findings

### 1. setup-uv v10.3.3 -> v10.4.0 (`assets/ci/github-deps-audit.yml`, `assets/ci/github-maintenance-gate.yml`)

- Evidence: `git log v10.3.3..v10.4.0` (14 commits). They add a `require-checksums` input
  (#1139), fix partial PEP 440 specifiers (#1128), repair cached Python junctions on Windows
  (#1122), refresh checksums for uv 0.13.7-0.13.9 (#1124, #1131, #1147), and bump CI and
  dependencies. `git diff v10.3.3 v10.4.0 -- action.yml` only adds
  `require-checksums` (default `"false"`) and rewords one output description. The runtime stays
  `node24`.
- Breaking-change risk: low. Neither shipped step passes a `with:` input, so the specifier fix
  and the new input do not apply. The new default keeps today's behavior. The release notes
  were not read, only the commit subjects and the `action.yml` diff.
- Call sites: the two `setup-uv` lines above (`git grep -n setup-uv -- '*.yml'`). Dependabot
  does not read `assets/ci/` (MAINTENANCE.md), so it will not bump them.
- Decision: `upgrade now`, as a product change (gate contents), not in a maintenance PR. Pin:
  v10.4.0 = `1db35dd8eee11c5894872e0b383ae6c406cf738d`. Whether the shipped gates should set
  `require-checksums: true` is a separate product decision. With it set, the step fails when no
  checksum is bundled for the requested uv version.

### 2. Baseline red locally: `test_help_is_short_and_names_the_exit_codes` fails on Python 3.11 (`tests/test_assets_copy.py:207`)

This is not a dependency finding. It changes the baseline status this run records, so it is
reported here.

- Evidence: `scripts/maintenance-baseline.sh` -> `baseline: 7/8 passed`, with unittest failing on
  `AssertionError: 25 not less than 25`. `python3 plugins/repo-maintenance/assets/maintenance-assets.py --help | wc -l`
  prints 25 lines on Python 3.11.18 for every `COLUMNS` value from 80 to 200. Python 3.11's
  argparse puts the `append-jobs` sub-command on a line of its own, with its help text on the
  next line. The `baseline` check of `main` at `b2e0758` passed in CI, which runs a newer
  Python. `scripts/maintenance-baseline.sh:22` names `python3 >= 3.11` as its minimum, so the
  baseline goes red on the oldest supported Python.
- Impact: every run in an environment with Python 3.11 (this cloud session) records a red
  baseline, so it delivers report jobs only.
- Proposal: make the test independent of the argparse version, for example by allowing 25 lines
  or by counting only the epilog, or shorten the help by one line. That is a test or product
  change for a normal PR, not for this one.

## Not done

No versions bumped (job rule). No code, test or gate contents changed.
