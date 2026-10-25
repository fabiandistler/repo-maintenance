# deps-audit - 2026-10-25

## Tooling coverage

`scripts/maintenance-scan.sh deps-audit` prints "No DESCRIPTION, pyproject.toml or requirements.txt
found. Nothing to scan." That is "no tooling coverage", not "nothing found". The audit covers the
catalog's analogue: SHA-pinned actions in `plugins/repo-maintenance/assets/ci/*.yml` and
`.github/workflows/`. Latest tags read with `git ls-remote --tags --refs`; changes read with
`git log <pinned>..<latest>` on a blobless clone. No advisory source exists for GitHub Actions
with the available tools, so no advisory finding is claimed.

## Pinned actions vs. latest tag

| Action | Pinned | Latest tag | Status |
|---|---|---|---|
| actions/checkout | v7.0.1 | v7.0.1 | current |
| actions/upload-artifact | v7.0.2 | v7.0.2 | current (finding 2 of 2026-10-08 adopted) |
| gitleaks/gitleaks-action | v3.0.0 | v3.0.0 | current (finding 1 of 2026-10-08 adopted) |
| r-lib/actions | v2.14.0 | v2.14.0 | current |
| astral-sh/setup-uv | v10.3.0 (1c37ad0) | v10.3.2 (07a047e) | 2 patches behind |
| zizmorcore/zizmor-action | v0.6.4 (cc914d7) | v0.8.0 (53290ba) | 2 minors behind |

## Findings

### 1. setup-uv v10.3.0 -> v10.3.2 (`assets/ci/github-deps-audit.yml:69`)

- Evidence: `git log v10.3.0..v10.3.2`: tool-checksum refreshes for uv 0.13.1-0.13.5, a Dependabot
  roll-up (#1101), "preserve cache error class names in save-cache bundle" (#1093), "Verify npm
  dependency signatures before builds" (#1027, build-time only), docs commits.
- Breaking-change risk: low. Patch releases, no input or output change in the log. Release
  notes were not read, only commit subjects.
- Call site: the one line above (`git grep -n setup-uv`).
- Decision: `upgrade now`, as a product change (gate contents), not in a maintenance PR.
  Pins: v10.3.2 = `07a047e608db84b3d8c06cd9a7c7dcc9c355c18e`.

### 2. zizmor-action v0.6.4 -> v0.8.0 (`assets/ci/github-maintenance-gate.yml:35`)

- Evidence: `git log v0.6.4..v0.8.0`: "Bootstrap zizmor without Docker" (#169, 2026-10-04),
  "Support prereleases" (#182), several "Sync zizmor versions" commits. `action.yml` at v0.8.0
  keeps the inputs the gate passes (`persona`, `min-severity`, `advanced-security`, `token`);
  `version` defaults to `latest`.
- Breaking-change risk: medium, not proven. #169 changes how zizmor is installed on the
  runner; its diff and the release notes were not read. The gate's inputs are unchanged.
- Call site: the one line above.
- Decision: `upgrade after check` - read #169, then bump in a normal PR and let the
  `maintenance-gate` run on it. Pin: v0.8.0 = `53290badfa369cb0bf7ad16342cb62c2fa47ac7b`.

### 3. Dependabot does not cover the shipped pins (no change, restated)

`.github/dependabot.yml` (github-actions, weekly, 7-day cooldown) bumps `.github/workflows/`
only. Findings 1 and 2 sit in `assets/ci/`, which it does not read; these pins stay with this
job. Both `.github/workflows/` pins (checkout v7.0.1, gitleaks v3.0.0) are current.

### 4. Observation for doc-drift, not a finding here

`plugins/repo-maintenance/README.md:21` names uv 0.11.22+ for `uv audit`; MAINTENANCE.md says
uv 0.12+. Left to the next `doc-drift` run; not verified which is right.

## Not done

No versions bumped (job rule). No code or gate contents changed.
