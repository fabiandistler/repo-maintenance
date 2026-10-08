# deps-audit - 2026-10-08

## Tooling coverage

`scripts/maintenance-scan.sh deps-audit` returns nothing here: no `DESCRIPTION`, `pyproject.toml`
or `requirements.txt` at the repo root (see MAINTENANCE.md, *Notes on the pre-stages*). That is
"no tooling coverage", not "nothing found". The audit below covers the analogue named in the
catalog: the SHA-pinned actions that ship in `plugins/repo-maintenance/assets/ci/*.yml` and
`.github/workflows/maintenance-gate.yml`. Latest tags were read with `git ls-remote --tags`.

## Pinned actions vs. latest tag

| Action | Pinned | Latest tag | Status |
|---|---|---|---|
| actions/checkout | v7.0.1 (3d3c42e) | v7.0.1 | current |
| astral-sh/setup-uv | v10.2.0 (c18668a) | v10.2.0 | current |
| zizmorcore/zizmor-action | v0.6.4 (cc914d7) | v0.6.4 | current |
| r-lib/actions | v2.14.0 (f9a764f) | v2.14.0 | current |
| actions/upload-artifact | v7.0.1 (043fb46) | v7.0.2 (cf430e0, merged 2026-10-07) | patch behind |
| gitleaks/gitleaks-action | v2.3.9 (ff98106) | v3.0.0 (e0c47f4) | major behind |

## Findings

### 1. gitleaks-action v2.3.9 -> v3.0.0 (used in `assets/ci/github-maintenance-gate.yml:59` and `.github/workflows/maintenance-gate.yml:33`)

- Evidence: README of tag v3.0.0, section "Migrating from v2 to v3": "v3 migrates the GitHub
  Actions runtime from Node 20 to Node 24. There are no changes to inputs, outputs, or
  behavior." `action.yml` at v3.0.0: `using: "node24"`. Commit e0c47f4 "chore: migrate to
  Node 24 runtime (v3)". Requires runner v2.327.1 or later.
- Breaking-change risk: low. All current GitHub-hosted runners qualify; self-hosted runners of
  target repos need runner >= 2.327.1.
- Call sites: the two lines above (`git grep -n gitleaks-action`).
- Decision: `upgrade now` - but as a product change (gate contents), not in a maintenance PR.
  The new pin would be `e0c47f4f8be36e29cdc102c57e68cb5cbf0e8d1e # v3.0.0`.
  Not verified: whether the gitleaks license/secret requirements changed; the release notes
  were not read beyond the README migration section.

### 2. upload-artifact v7.0.1 -> v7.0.2 (used in `assets/ci/github-deps-audit.yml:45`)

- Evidence: tag v7.0.2 = cf430e0, "Merge pull request #822 ... prepare-upload-v7-0-2",
  2026-10-07. Patch release inside the same major.
- Breaking-change risk: low (patch). Changelog body not read; only the tag and merge commit.
- Decision: `upgrade now` as a product change.

### 3. Minimum tool versions in README (uv 0.12+ for `uv audit`)

Not checked in this run (no uv release notes read). Left open.

### 4. Advisories

No advisory lookup was possible for GitHub Actions with the available tools. No finding claimed.

## Recommendations

- Neither Renovate nor Dependabot is configured. The plain pin bumps above belong there
  (Dependabot `github-actions` ecosystem handles SHA pins with version comments), not in an
  agent run.
- One-off `issue_comment` check: `grep -rl 'issue_comment' .github/workflows/ assets/ci/` matched only a
  comment in `github-maintenance-gate.yml:24`; no workflow uses that trigger.

## Not done

No versions were bumped (job rule). No code or gate contents changed.
