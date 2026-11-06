# deps-audit - 2026-11-06

## Tooling coverage

`scripts/maintenance-scan.sh deps-audit` prints `[skipped]` (no DESCRIPTION, pyproject.toml or
requirements.txt) and reports Dependabot as configured. That is "no tooling coverage", not
"nothing found". The audit covers the catalog's analogue: the SHA-pinned actions in
`plugins/repo-maintenance/assets/ci/*.yml` and `.github/workflows/`, the zizmor `version` input,
and the vendored Bats tags. Latest tags read with `git ls-remote --tags --refs`; changes read with
`git log <pinned>..<latest>` on blobless clones (commit subjects, plus the `action.yml` diff for
zizmor-action). No advisory source exists for GitHub Actions with the available tools, so no
advisory finding is claimed. The `issue_comment` one-off check found no workflow using it.

## Pinned versions vs. latest tag

| Item | Pinned | Latest tag | Status |
|---|---|---|---|
| actions/checkout | v7.0.1 | v7.0.1 | current |
| actions/upload-artifact | v7.0.2 | v7.0.2 | current |
| gitleaks/gitleaks-action | v3.0.0 | v3.0.0 | current |
| r-lib/actions | v2.14.0 | v2.14.0 | current |
| astral-sh/setup-uv (`assets/ci/github-deps-audit.yml`) | v10.3.2 | v10.3.3 | 1 patch behind |
| zizmorcore/zizmor-action (`assets/ci/github-maintenance-gate.yml`) | v0.8.0 | v0.8.1 | 1 patch behind |
| zizmor `version` input (same file, line 41) | 1.31.1 | 1.32.0 | 1 minor behind |
| bats-core | v1.14.0 | v1.14.0 | current |
| bats-support | v0.3.0 | v0.3.0 | current |
| bats-assert | v2.2.4 | v2.2.4 | current |

## Findings

### 1. setup-uv v10.3.2 -> v10.3.3 (`assets/ci/github-deps-audit.yml`)

- Evidence: `git log v10.3.2..v10.3.3`: "Use Astral mirror for version manifests with GitHub
  fallback" (#1119), checksum refresh for uv 0.13.6 (#1117), whitespace and `~=` fixes in uv
  requirement specifiers (#1112, #1111), "only report a saved cache when saving succeeded" (#1110).
- Breaking-change risk: low. Patch release, no input change in the log. Release notes not read,
  only commit subjects.
- Call site: the one `setup-uv` line (`git grep -n setup-uv`).
- Decision: `upgrade now`, as a product change (gate contents), not in a maintenance PR.
  Pin: v10.3.3, SHA to be resolved with `git ls-remote` when bumping.

### 2. zizmor-action v0.8.0 -> v0.8.1 (`assets/ci/github-maintenance-gate.yml`)

- Evidence: `git log v0.8.0..v0.8.1`: four commits (zizmor version sync #191, dependency bumps
  #189 and #185, README #186). `git diff v0.8.0 v0.8.1 -- action.yml`: only the pinned
  `codeql-action/upload-sarif` moves (v4.38.3 -> v4.39.1); no input changes.
- Breaking-change risk: low. The gate does not pass `advanced-security`, so the changed step
  is not run.
- Decision: `upgrade now`, product change.

### 3. zizmor 1.31.1 -> 1.32.0 (`version:` input, `assets/ci/github-maintenance-gate.yml:41`)

- Evidence: `git log v1.31.1..v1.32.0` lists new and changed audits, among them "Plumb
  lockfiles into audits" (#2463), "Generalize exception logic in dangerous-triggers" (#2506),
  "Remove github.event.pull_request.sender" (#2456), "bot-conditions: support reusable
  workflows" (#2457), plus `docs/usage.md` growing by about 90 lines.
- Breaking-change risk: medium, not proven. A new minor can add findings that fail the gate in
  target repos (`--min-severity=medium` blocks). The release notes and the changed audits'
  docs were not read.
- Decision: `upgrade after check` - run `zizmor@1.32.0` over `assets/ci/`, `.github/workflows/`
  and a bootstrapped sample repo first; bump the pin in a normal PR only if the findings do not
  change. `scripts/maintenance-baseline.sh` pins its own zizmor and needs the same bump.

### 4. Observation for doc-drift, not a finding here

`plugins/repo-maintenance/README.md:24` names uv 0.11.22+ for `uv audit`; the latest uv tag is
0.13.7. Whether 0.11.22 is still the first release with SARIF output was not re-verified.

## Not done

No versions bumped (job rule). No code or gate contents changed.
