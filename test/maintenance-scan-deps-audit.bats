#!/usr/bin/env bats
# maintenance-scan.sh deps-audit against temp Git repos, with python3, Rscript and uv
# stubbed or absent: which checks run or are blocked (exit 6, #83, #96), not their
# findings - those are in tests/test_r_advisories.py. Its Renovate/Dependabot config
# check needs no tools; the Dependabot run check is in maintenance-scan-dependabot.bats.

setup() {
  load test_helper
  load scan_helper
}

@test "deps-audit without DESCRIPTION/pyproject.toml/requirements.txt skips the package audit and recommends Dependabot, no tools needed" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" deps-audit
  assert_success
  assert_output --partial "[skipped] no DESCRIPTION, pyproject.toml or requirements.txt -> R and Python package audit"
  assert_output --partial "Neither Renovate nor Dependabot is configured."
  refute_output --partial "[blocked]"
  assert_stderr ""
}

@test "deps-audit recognizes both Dependabot config extensions and skips the run check without an origin" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  mkdir .github
  local config
  for config in .github/dependabot.yml .github/dependabot.yaml; do
    : >"$config"
    run --separate-stderr env PATH="$(bare_path)" "$SCAN" deps-audit
    assert_success
    assert_output --partial "[skipped] Dependabot update runs: origin is not a github.com URL"
    rm "$config"
  done
}

# Every Renovate config file location deps-audit must recognize (#102).
@test "deps-audit defers to Renovate in every config file location it reads" {
  local f
  for f in renovate.json renovate.jsonc renovate.json5 \
    .github/renovate.json .github/renovate.jsonc .github/renovate.json5 \
    .gitlab/renovate.json .gitlab/renovate.jsonc .gitlab/renovate.json5 \
    .renovaterc .renovaterc.json .renovaterc.jsonc .renovaterc.json5; do
    rm -rf "${BATS_TEST_TMPDIR}/repo"
    new_repo "${BATS_TEST_TMPDIR}/repo"
    cd "${BATS_TEST_TMPDIR}/repo"
    mkdir -p "$(dirname "$f")"
    : >"$f"
    run --separate-stderr env PATH="$(bare_path)" "$SCAN" deps-audit
    assert_success
    assert_output --partial "Renovate/Dependabot is configured - the update work belongs there." ||
      fail "not recognized: $f"
  done
}

@test "deps-audit defers to a \"renovate\" key in package.json, not to any package.json" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '{\n  "name": "x",\n  "renovatebot": 1\n}\n' >package.json
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" deps-audit
  assert_output --partial "Neither Renovate nor Dependabot is configured."
  printf '{\n  "name": "x",\n  "renovate" : { "extends": ["config:recommended"] }\n}\n' >package.json
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" deps-audit
  assert_success
  assert_output --partial "Renovate/Dependabot is configured - the update work belongs there."
}

@test "deps-audit in an R repo without renv.lock runs the OSV CRAN check, not oysteR" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\nImports: gh\n' >DESCRIPTION
  stub python3
  stub Rscript
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "[skipped] no renv.lock -> renv::vulns()"
  assert_output --partial "R: DESCRIPTION constraints vs. OSV CRAN advisories"
  refute_output --partial "oysteR"
  run cat "$STUB_LOG"
  assert_output --partial "python3 $(dirname "$SCAN")/maintenance-r-advisories.py"
  refute_output --partial "oysteR"
}

@test "deps-audit with the scanner vendored alone blocks the OSV CRAN check, naming the helpers" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\n' >DESCRIPTION
  mkdir scripts
  cp "$SCAN" "$(dirname "$SCAN")/maintenance-scan-update-automation.sh" scripts/
  stub python3
  stub Rscript
  run --separate-stderr scripts/maintenance-scan.sh deps-audit
  assert_failure 6
  assert_output --partial "[blocked] OSV CRAN advisories: tool missing - maintenance-r-advisories.py or maintenance-new-deps.py next to the scanner"
  assert_stderr --partial "Blocked: 1 check(s) could not run in this environment (exit 6):"
  run cat "$STUB_LOG"
  refute_output --partial "python3"
}

@test "deps-audit with the scanner vendored without its update-automation sibling exits 3" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  mkdir scripts
  cp "$SCAN" scripts/
  run --separate-stderr scripts/maintenance-scan.sh deps-audit
  assert_failure 3
}

@test "deps-audit with the OSV dump unreachable exits 6 after running the other checks" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\nImports: gh\n' >DESCRIPTION
  stub python3 6
  stub Rscript
  run --separate-stderr "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "[blocked] OSV CRAN advisories: unreachable - OSV CRAN dump"
  assert_output --partial "R: outdated packages (old.packages)"
  assert_stderr --partial "Blocked: 1 check(s) could not run in this environment (exit 6):"
  assert_stderr --partial "  OSV CRAN advisories: unreachable - OSV CRAN dump"
  # #193 (mutant #65): exit 6 is blocked only - no [not checked] entry from the *) branch.
  refute_output --partial "[not checked]"
  refute_stderr --partial "Not checked:"
  run cat "$STUB_LOG"
  assert_output --partial "Rscript -e"
}

@test "deps-audit with the OSV dump unreadable (helper exit 3) is not blocked, exit 0" {
  # maintenance-r-advisories.py prints its own "not checked" line for exit 3.
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\nImports: gh\n' >DESCRIPTION
  stub python3 3
  stub Rscript
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "R: DESCRIPTION constraints vs. OSV CRAN advisories"
  refute_output --partial "[blocked] OSV CRAN advisories"
  refute_output --partial "[not checked] OSV CRAN advisories"
  refute_stderr --partial "Blocked:"
  refute_stderr --partial "Not checked:"
}

@test "deps-audit with the OSV CRAN helper crashing (exit 1) reports the check as not checked" {
  # Not blocked: a crash is a bug in the helper, not a missing tool or source (#125).
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\nImports: gh\n' >DESCRIPTION
  stub python3 1
  stub Rscript
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "[not checked] OSV CRAN advisories: maintenance-r-advisories.py exited 1 (error above)"
  refute_output --partial "[blocked] OSV CRAN advisories"
  assert_stderr --partial "Not checked: 1 check(s) failed with an error"
  assert_stderr --partial "  OSV CRAN advisories: maintenance-r-advisories.py exited 1 (error above)"
  refute_stderr --partial "Blocked:"
}

@test "deps-audit with renv.lock but neither R nor python3 exits 6 naming each missing tool" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\n' >DESCRIPTION
  printf '{}\n' >renv.lock
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "[blocked] renv::vulns(): tool missing - Rscript"
  assert_output --partial "[blocked] OSV CRAN advisories: tool missing - python3"
  assert_output --partial "[blocked] old.packages(): tool missing - Rscript"
  assert_stderr --partial "Blocked: 3 check(s)"
}

@test "deps-audit with R unable to reach its sources blocks renv::vulns() and old.packages()" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\n' >DESCRIPTION
  printf '{}\n' >renv.lock
  stub python3
  stub Rscript 6
  run --separate-stderr "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "[blocked] renv::vulns(): unreachable - Posit PM Vulnerability API"
  assert_output --partial "[blocked] old.packages(): unreachable - CRAN mirror"
  assert_stderr --partial "Blocked: 2 check(s)"
}

@test "deps-audit with renv or curl missing in R blocks renv::vulns() as a missing tool" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\n' >DESCRIPTION
  printf '{}\n' >renv.lock
  stub python3
  stub Rscript 3
  run --separate-stderr "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "[blocked] renv::vulns(): tool missing - R package renv or curl"
  # #193 (mutant #59): exit 3 is "tool missing" only, not also "unreachable". The second
  # blocked check is old.packages(), whose Rscript stub exits 3 too.
  refute_output --partial "[blocked] renv::vulns(): unreachable"
  assert_stderr --partial "Blocked: 2 check(s)"
}

@test "deps-audit in a uv.lock repo without uv exits 6 for the outdated and audit checks" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  : >uv.lock
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "[blocked] uv tree --outdated: tool missing - uv"
  assert_output --partial "[blocked] uv audit: tool missing - uv"
}

@test "deps-audit with uv audit failing on an error (uv exit 2) blocks the check, exit 6" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  : >uv.lock
  stub uv 2
  run --separate-stderr "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "[blocked] uv audit: unreachable - OSV or package index"
  run grep -c '^uv audit --locked' "$STUB_LOG"
  assert_output "1"
}

@test "deps-audit with uv audit reporting findings (uv exit 1) is not blocked, exit 0" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  : >uv.lock
  stub uv 1
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  refute_output --partial "[blocked]"
}

# pip_audit_repo STATUS STDOUT STDERR - a requirements.txt repo with a .venv, uv stubbed
# and a uvx that logs its arguments, prints STDOUT and STDERR and exits STATUS.
pip_audit_repo() {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo" || return
  printf 'requests==2.0.0\n' >requirements.txt
  mkdir .venv
  stub uv
  printf '%s' "$2" >"${BATS_TEST_TMPDIR}/uvx.out"
  printf '%s' "$3" >"${BATS_TEST_TMPDIR}/uvx.err"
  printf '#!/usr/bin/env bash\necho "uvx $*" >>"%s"\ncat "%s"\ncat "%s" >&2\nexit %s\n' \
    "$STUB_LOG" "${BATS_TEST_TMPDIR}/uvx.out" "${BATS_TEST_TMPDIR}/uvx.err" "$1" >"${BATS_TEST_TMPDIR}/bin/uvx"
  chmod +x "${BATS_TEST_TMPDIR}/bin/uvx"
}

# #318: pip-audit exits 1 on findings and on errors alike; only its JSON report tells them apart.
@test "deps-audit with pip-audit finding vulnerabilities lists them and is not tagged as failed, exit 0" {
  pip_audit_repo 1 '{"dependencies": [{"name": "requests", "version": "2.0.0", "vulns": [{"id": "PYSEC-2014-13", "fix_versions": ["2.3.0"], "aliases": [], "description": "x"}, {"id": "PYSEC-2014-14", "fix_versions": ["2.3.0"], "aliases": [], "description": "y"}]}], "fixes": []}'
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  assert_output --partial '"id": "PYSEC-2014-13"'
  assert_output --partial "pip-audit: 2 known vulnerabilities in requirements.txt (JSON report above)"
  refute_output --partial "[blocked]"
  refute_output --partial "[not checked]"
  assert_stderr ""
  run cat "$STUB_LOG"
  assert_output --partial "uvx pip-audit -r requirements.txt --format json"
}

@test "deps-audit with pip-audit finding no vulnerabilities reads as clean, exit 0" {
  pip_audit_repo 0 '{"dependencies": [{"name": "requests", "version": "2.32.0", "vulns": []}], "fixes": []}'
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  assert_output --partial "pip-audit: no known vulnerabilities in requirements.txt"
  refute_output --partial "[blocked]"
  refute_output --partial "[not checked]"
  assert_stderr ""
}

@test "deps-audit with pip-audit unable to reach PyPI or OSV blocks the check, exit 6" {
  pip_audit_repo 1 '' "requests.exceptions.ConnectionError: HTTPSConnectionPool(host='pypi.org', port=443): Max retries exceeded with url: /pypi/requests/2.0.0/json"
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "Max retries exceeded"
  assert_output --partial "[blocked] pip-audit: unreachable - PyPI, OSV or package index (pip-audit error above)"
  assert_stderr --partial "Blocked: 1 check(s)"
}

@test "deps-audit with pip-audit failing without a report for another reason marks it not checked" {
  pip_audit_repo 1 '' 'ERROR:pip_audit._cli:Failed to install packages: No matching distribution found for no-such-pkg==1.0'
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  assert_output --partial "No matching distribution found"
  assert_output --partial "[not checked] pip-audit: no report - pip-audit exited 1 (error above)"
  refute_output --partial "[blocked]"
  assert_stderr --partial "Not checked: 1 check(s)"
}

@test "deps-audit in a Python repo with nothing to audit skips the vulnerability scan, exit 0" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  mkdir .venv
  stub uv
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "[skipped] no uv.lock or requirements.txt -> vulnerability scan"
  refute_output --partial "[blocked]"
}

# #149: without a project environment `uv pip list --outdated` lists the system Python's
# packages, with exit 0 and no marker.
@test "deps-audit with uv.lock and no .venv reads the outdated pins from the lock, never the system Python" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\ndependencies = ["requests==2.19.0"]\n' >pyproject.toml
  printf 'version = 1\n' >uv.lock
  stub uv
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  run cat "$STUB_LOG"
  assert_output --partial "uv tree --outdated --depth 1 --frozen"
  refute_output --partial "uv pip list"
}

@test "deps-audit with requirements.txt and no project environment blocks uv pip list --outdated, exit 6" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'requests==2.19.0\n' >requirements.txt
  stub uv
  stub uvx
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "[blocked] uv pip list --outdated: no project environment - no .venv, VIRTUAL_ENV unset"
  assert_stderr --partial "Blocked: 1 check(s)"
  run cat "$STUB_LOG"
  refute_output --partial "uv pip list"
  assert_output --partial "uvx pip-audit -r requirements.txt"
}

@test "deps-audit with requirements.txt lists outdated packages from .venv or VIRTUAL_ENV" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'requests==2.19.0\n' >requirements.txt
  stub uv
  stub uvx
  run --separate-stderr env VIRTUAL_ENV="${BATS_TEST_TMPDIR}/env" "$SCAN" deps-audit
  assert_success
  mkdir .venv
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  refute_output --partial "[blocked]"
  run grep -c '^uv pip list --outdated' "$STUB_LOG"
  assert_output "2"
}

# #193 (mutant #53): the skip is for a repo with neither package kind, not for one with
# only one of them.
@test "deps-audit in an R-only or a Python-only repo does not print the no-package skip" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\n' >DESCRIPTION
  stub python3
  stub Rscript
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "R: DESCRIPTION constraints vs. OSV CRAN advisories"
  refute_output --partial "[skipped] no DESCRIPTION, pyproject.toml or requirements.txt"
  rm DESCRIPTION
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  mkdir .venv
  stub uv
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "Python: outdated packages (uv)"
  refute_output --partial "[skipped] no DESCRIPTION, pyproject.toml or requirements.txt"
}

# #193 (mutant #72): uv tree failing is noted as skipped; uv tree succeeding is not.
@test "deps-audit prints [skipped] uv tree --outdated only when uv tree fails" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  : >uv.lock
  stub uv 1
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_line "[skipped] uv tree --outdated"
  stub uv 0
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  refute_output --partial "[skipped] uv tree --outdated"
}

# #193 (mutant #79): the same for uv pip list in a requirements.txt repo with a .venv.
@test "deps-audit prints [skipped] uv pip list --outdated only when uv pip list fails" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'requests==2.19.0\n' >requirements.txt
  mkdir .venv
  stub uvx
  stub uv 1
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  assert_line "[skipped] uv pip list --outdated"
  stub uv 0
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  refute_output --partial "[skipped] uv pip list --outdated"
}

# ci_audit_repo - a uv.lock repo whose vulnerability scan runs in the CI workflow
# maintenance-deps-audit.yml, with uv stubbed.
ci_audit_repo() {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo" || return
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  : >uv.lock
  mkdir -p .github/workflows
  : >.github/workflows/maintenance-deps-audit.yml
  stub uv
}

# #193 (mutants #81, #83): uv.lock plus the CI workflow defers the scan to CI, and lists
# the latest scheduled run only when gh is there.
@test "deps-audit with uv.lock and the deps-audit workflow defers to CI and lists its latest run with gh" {
  ci_audit_repo
  stub gh
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "Scanned in CI (uv audit, workflow maintenance-deps-audit)."
  refute_output --partial "[blocked]"
  run cat "$STUB_LOG"
  assert_output --partial "gh run list --workflow maintenance-deps-audit.yml --event schedule --limit 1"
  refute_output --partial "uv audit"
}

@test "deps-audit with uv.lock and the deps-audit workflow but no gh defers to CI without calling gh" {
  ci_audit_repo
  run --separate-stderr env PATH="${BATS_TEST_TMPDIR}/bin:$(bare_path)" "$SCAN" deps-audit
  assert_success
  assert_output --partial "Scanned in CI (uv audit, workflow maintenance-deps-audit)."
  refute_output --partial "command not found"
  refute_output --partial "[blocked]"
  run cat "$STUB_LOG"
  refute_output --partial "gh "
  refute_output --partial "uv audit"
}

@test "the dependency audit reference describes the outdated check" {
  local jobs="${REPO_ROOT}/plugins/repo-maintenance/skills/maintenance-run/references/deps-audit.md"
  run grep -F 'runs `uv tree --outdated --depth 1' "$jobs"
  assert_success
  run grep -F 'back to the system interpreter' "$jobs"
  assert_success
  run grep -F 'fails without a virtual environment' "$jobs"
  assert_failure
}
