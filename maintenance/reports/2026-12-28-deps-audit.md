# deps-audit - 2026-12-28

## Tooling coverage

`scripts/maintenance-scan.sh deps-audit` exits 0, prints `[skipped]` (no DESCRIPTION,
pyproject.toml or requirements*.txt) and reports Renovate/Dependabot as configured and working
(no `[finding] Dependabot:` line). So the tools do not cover the packages here; it does not mean
nothing was found. The audit covers the catalog's analogue: action pins, tool versions in the
shipped gates, hook fragments and baseline, the mutation tools, and the vendored Bats tags.

Sources: `git ls-remote --tags` for tags (every action SHA below matches its tag), the PyPI JSON
API for release dates, and its `vulnerabilities` field for advisories against the pinned PyPI
versions. Not covered: advisories for GitHub Actions, bashtion and muttest (no source available),
and the CRAN release of muttest (the session's network blocks CRAN and api.osv.dev).

`issue_comment` one-off check: the grep matches only a comment in
`.github/workflows/issue-triage.yml:16`. No workflow uses the trigger.

The baseline is `8/8 passed` in this session.

## Pinned versions vs. latest release

| Item | Pinned | Latest | Status |
|---|---|---|---|
| actions/checkout, actions/upload-artifact | v7.0.1, v7.0.2 | same | current |
| astral-sh/setup-uv | v10.4.2 | v10.4.2 | current |
| gitleaks-action, gitleaks binary (Azure) | v3.0.0, 8.30.1 | same | current |
| zizmor-action | v0.9.2 | v0.9.2 | current (v0.10.0-rc1 is a pre-release) |
| r-lib/actions | v2.14.1 | v2.14.1 | current (finding 2 of 2026-12-19 landed) |
| anthropics/claude-code-action | v1.0.298 | v1.0.298 | current |
| zizmor, bandit, license-audit, deptry, actionlint-py | 1.33.1, 1.9.4, 1.0.0, 0.25.1, 1.7.12.25 | same | current |
| bats-core / bats-support / bats-assert | v1.14.0 / v0.3.0 / v2.2.4 | same | current (`v2.2.5-0` is a pre-release tag) |
| ty in the prek-hooks python fragment | v0.0.84 | v1.5.0 (2026-12-17) | finding 1 |
| `PYTEST` (`scripts/maintenance-baseline.sh:18`) | 8.4.2 | 9.2.0 (2026-10-27) | finding 2 |
| ruff in both gates and the python fragment | 0.17.7 | 0.17.8 (2026-12-17) | leave as is, see below |
| `PREK` (`scripts/maintenance-baseline.sh:15`) | 0.6.1 | 0.6.2 (2026-12-21) | leave as is, see below |
| bashtion (`maintenance-mutation-bash`) | 0.2.0 | 0.2.3 (2026-12-13) | leave as is, see below |
| cosmic-ray (`maintenance-mutation-python:42`) | 8.9.0 | 8.10.0 (2026-12-27) | inside the 7-day wait, eligible 2027-01-03 |
| uv in the shipped gates | not pinned | 0.14.0 (2026-12-17) | leave as is, see below |
| fabiandistler/agents factory callers | 2e23df0 | not read | Dependabot's group `agents` |

The hook revs in `.pre-commit-config.yaml` move with `prek update --cooldown-days 7` and are not
audited here.

## Findings

### 1. prek-hooks pins ty v0.0.84 and still calls ty 0.0.x, but set-up repos get stable 1.5.0

- Where: `plugins/repo-maintenance/skills/prek-hooks/references/fragments/python.yaml:14,21`,
  `plugins/repo-maintenance/skills/prek-hooks/SKILL.md:50`,
  `plugins/repo-maintenance/skills/prek-hooks/references/decisions.md:31`, and the same comment in
  this repo's `.pre-commit-config.yaml:52`.
- Evidence: ty 1.0.0 (2026-12-01) is "the first stable release" (ty `CHANGELOG.md`). ty-pre-commit
  v1.5.0 is 11 days old, so the `prek update --cooldown-days 7` in `setup-hooks.sh:391` can move a
  new repo from v0.0.84 to v1.5.0. The copied comment then says "ty is at 0.0.x" above a 1.x rev,
  and `decisions.md` gives breaking patch releases as a known issue. If the update fails, the
  script keeps the fragment pin, a release from 2026-09-24.
- Breaking-change risk: the *Breaking changes* sections after 0.0.84 mostly rename or split rules
  (0.0.100, 0.0.102, 0.0.105, 0.0.106, 0.0.108). 1.3.0 wants `django-stubs` instead of
  `django-types`; 1.4.0 needs uv 0.13.2+ when uv integration is enabled and renames
  `unused-awaitable`. A new repo has no ty suppressions yet, so the renames do not hit it. In the
  hook definition only `--ty-version` differs between v0.0.84 and v1.5.0.
- Measured: `ty check .` passes on this repo with 0.0.84, 0.0.95 and 1.5.0.
- Decision: `upgrade now`, as a product change. Set the fragment to v1.5.0 =
  `f9a43c7988c5e69c3889462b567eafc3524a8f23`, update `SKILL.md`, and rewrite the "0.0.x" text in
  the fragment, `decisions.md` and `.pre-commit-config.yaml`. Effort: four files, a few lines.

### 2. The baseline runs pytest 8.4.2, which has a published advisory (CVE-2025-71176)

- Where: `scripts/maintenance-baseline.sh:16-18`, and the run instructions in
  `tests/test_mutation_python_pytest.py:4`.
- Evidence: PyPI lists GHSA-6w46-j5rx-g56g / PYSEC-2026-1845 for 8.4.2: pytest through 9.0.2 uses
  predictable `/tmp/pytest-of-{user}` directories, which lets a local user cause a denial of
  service or possibly gain privileges. Fixed in 9.0.3. The 2026-12-19 report called the old pin
  deliberate and did not check it for advisories.
- Reachability: low. It needs another local user on the machine, and no Python asset or test here
  uses `tmp_path` or `tmpdir`. GitHub-hosted runners are single-use.
- The pin has no remaining reason: its comment calls it the release of the #333 reproduction.
  `tests/test_mutation_python_pytest.py` passes on 8.4.2, 9.0.3 and 9.2.0. With the #333 fix
  (`PYTEST_DONT_REWRITE` in `maintenance_mutation_hook.py:31`) removed in a scratch copy, it fails
  on all three. So the guard still works on a fixed release.
- Breaking-change risk (pytest changelog, 9.0.0 to 9.2.0): Python 3.9 dropped (the baseline needs
  3.11+), overlapping path arguments merged, and since 9.2.0 a plugin that fails to import exits
  with 3 or 4 instead of 1. The backend loads its crash log through `PYTEST_PLUGINS`; the test
  above covers that path and passes.
- Decision: `upgrade now` in a normal PR: `PYTEST=9.2.0`, with the comment and the test's docstring
  updated.

## Newer releases left as they are (no issue)

- **ruff 0.17.7 -> 0.17.8**: the default rule changes in its changelog are preview only.
  `--show-settings` lists 409 enabled rules in both versions; two were renamed (`C413`, `C419`),
  none added or removed. `ruff check .` passes on this repo with 0.17.7 and 0.17.8, so I expect
  the gate and a hook at 0.17.8 to agree.
- **prek 0.6.1 -> 0.6.2**: no *Breaking changes* section; new JSON parser and fixes for hook types
  this repo does not use. The six Bats files that name prek pass with 0.6.2 (93/93).
- **bashtion 0.2.0 -> 0.2.3**: no `.go` file changed. The only code difference is the parser
  dependency `mvdan.cc/sh` 3.11.0 -> 3.15.0. A bump needs four new SHA-256 values approved by the
  maintainer, with no known gain.
- **uv 0.14.0**: `setup-uv` gets no `version` in the shipped gates, so they are not held at an older
  uv. The breaking changes read do not touch the gates' commands.
  `uv audit --locked --preview-features audit-command` still runs on 0.14.0; that was tried on a
  project without dependencies, so the OSV query itself was not exercised.

## Not done

No versions bumped (job rule). No code, test or gate contents changed.
