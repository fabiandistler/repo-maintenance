# deps-audit - 2026-12-05

## Tooling coverage

`scripts/maintenance-scan.sh deps-audit` prints `[skipped]` (no DESCRIPTION, pyproject.toml or
requirements.txt) and reports Renovate/Dependabot as configured, with no `[finding] Dependabot:`
line. That is "no tooling coverage" for packages, not "nothing found". The audit covers the
catalog's analogue: the SHA-pinned actions in `plugins/repo-maintenance/assets/ci/*.yml` and
`.github/workflows/`, the zizmor `version` input, and the vendored Bats tags. Latest tags were read
with `git ls-remote --tags --refs`, changes with `git log <pinned>..<latest>` and the `action.yml`
diff on a blobless clone, and zizmor's changes from `docs/release-notes.md` at `v1.33.1`. None of
the available tools has an advisory source for GitHub Actions, so the report claims no advisory
finding.

`issue_comment` one-off check: the grep matches `.github/workflows/issue-triage.yml`, but only in
the comment at line 13 explaining that the trigger was dropped. Its `on:` holds `issues` and
`workflow_dispatch`, so no workflow uses the trigger.

The baseline is `8/8 passed` in this session. Finding 2 of the 2026-11-21 report (the Python 3.11
help-length test) no longer reproduces.

## Pinned versions vs. latest tag

| Item | Pinned | Latest tag | Status |
|---|---|---|---|
| actions/checkout | v7.0.1 | v7.0.1 | current |
| actions/upload-artifact | v7.0.2 | v7.0.2 | current |
| gitleaks/gitleaks-action | v3.0.0 | v3.0.0 | current |
| r-lib/actions | v2.14.0 | v2.14.0 | current |
| astral-sh/setup-uv (`assets/ci/github-deps-audit.yml:35`, `assets/ci/github-maintenance-gate.yml:88`) | v10.4.0 | v10.4.2 | 2 patches behind |
| zizmorcore/zizmor-action (`assets/ci/github-maintenance-gate.yml:40`) | v0.8.1 | v0.9.2 | 1 minor behind |
| zizmor `version` input (`assets/ci/github-maintenance-gate.yml:42`) and `ZIZMOR` (`scripts/maintenance-baseline.sh:13`) | 1.32.0 | 1.33.1 (PyPI) | 1 minor behind |
| anthropics/claude-code-action (`.github/workflows/` only) | v1.0.290 | v1.0.295 | Dependabot's (7-day cooldown) |
| fabiandistler/agents factory callers | 8d6da98 | main 93993c7 | shared pin, bumped by hand (AGENTS.md); leave open |
| bats-core | v1.14.0 | v1.14.0 | current |
| bats-support | v0.3.0 | v0.3.0 | current |
| bats-assert | v2.2.4 | v2.2.4 | current |

The setup-uv finding of the 2026-11-21 report has landed: both templates pin v10.4.0 (`453abda`).

## Findings

### 1. setup-uv v10.4.0 -> v10.4.2 (`assets/ci/github-deps-audit.yml`, `assets/ci/github-maintenance-gate.yml`)

- Evidence: `git log v10.4.0..v10.4.2` (8 commits): checksums for uv 0.13.10-0.13.12 (#1157,
  #1158, #1163), docs and release-workflow changes, a zizmor-action bump in its own CI, and #1164
  "Respect the mirror setting when selecting the version manifest". `git diff v10.4.0 v10.4.2 --
  action.yml` only rewords the `download-from-astral-mirror` description to "Use the Astral mirror
  for the default version manifest and uv release archives." (default stays `"true"`).
- Breaking-change risk: low. Neither shipped step passes a `with:` input, so the default mirror
  setting now also selects the version manifest. That is a download source change, not a change
  in which uv is installed. Only the commit subjects and the `action.yml` diff were read, not the
  release notes.
- Call sites: the two `setup-uv` lines above (`git grep -n setup-uv -- '*.yml'`). Dependabot does
  not read `assets/ci/` (MAINTENANCE.md), so it will not bump them.
- Decision: `upgrade now`, as a product change (gate contents), not in a maintenance PR. Pin:
  v10.4.2 = `36300bab3f61b84e19f32b6bd26b7897f3c7e951` (2026-12-02).

### 2. zizmor-action v0.8.1 -> v0.9.2 (`assets/ci/github-maintenance-gate.yml:40`)

- Evidence: `git log v0.8.1..v0.9.2` (8 commits): #198 adds `--strict-collection` support, plus
  pin bumps and "Sync zizmor versions" (#199, #201). `git diff v0.8.1 v0.9.2 -- action.yml` adds
  the `strict-collection` input (default `"false"`, passed as `GHA_ZIZMOR_STRICT_COLLECTION`) and
  bumps `github/codeql-action/upload-sarif` from v4.39.1 to v4.39.3, used only with
  `advanced-security: true`.
- Breaking-change risk: low. The gate passes `version`, `persona`, `min-severity`,
  `advanced-security: false` and `annotations: true`, all unchanged in v0.9.2. The new input
  defaults to today's behavior. The zizmor version sync does not apply, because the gate pins
  `version` (finding 3).
- Decision: `upgrade now`, as a product change. Pin: v0.9.2 =
  `1b4550e929643b8b26a62303c6bd64814271a4f1` (2026-11-22). Whether the gate should set
  `strict-collection: true` is a separate product decision.

### 3. zizmor 1.32.0 -> 1.33.1 (`assets/ci/github-maintenance-gate.yml:42`, `scripts/maintenance-baseline.sh:13`)

- Evidence: zizmor `docs/release-notes.md` at `v1.33.1`. 1.33.0 adds the `dangerous-checkout`
  audit (limited to actions/checkout), makes `impostor-commit` and `ref-confusion` aware of
  workflow lockfiles, extends `dependabot-cooldown` to the `semver-*-days` settings, and fixes
  several crashes and a false positive in `undocumented-permissions`. 1.33.1 fixes a failure on
  `services:` bodies that are expressions (#2579).
- Breaking-change risk: low for this repo. A new audit can turn a target repo's gate red, which is
  the point of pinning. Ran `uvx zizmor@1.33.1 --offline --persona=regular --min-severity=medium`
  over the baseline's targets (`assets/ci/github-*.yml`, `.github/workflows/`,
  `.github/dependabot.yml`): "No findings to report. (4 ignored, 34 suppressed)", exit 0, the same
  result as 1.32.0 in the baseline. Without `--min-severity`, `dangerous-checkout` reports nothing
  either.
- Call sites: the gate's `version:` input and `ZIZMOR=` in the baseline script, which
  MAINTENANCE.md keeps on one release. Dependabot bumps the action SHA, not this input.
- Decision: `upgrade now`, both lines in one product PR, together with finding 2.

## Not done

No versions bumped (job rule). No code, test or gate contents changed. The factory caller pin
(8d6da98 vs. agents `main` 93993c7) is bumped by hand in one PR per AGENTS.md; this run files no
issue for it.
