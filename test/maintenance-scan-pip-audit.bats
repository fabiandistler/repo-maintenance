#!/usr/bin/env bats
# maintenance-scan.sh deps-audit on a requirements.txt repo with uvx stubbed: how
# pip_audit_requirements judges pip-audit's JSON report and errors (#318), since
# pip-audit exits 1 on findings and on errors alike.

setup() {
  load test_helper
  load scan_helper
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
  assert_output --partial "[blocked] pip-audit requirements.txt: unreachable - PyPI, OSV or package index (pip-audit error above)"
  assert_stderr --partial "Blocked: 1 check(s)"
}

@test "deps-audit with pip-audit failing without a report for another reason marks it not checked" {
  pip_audit_repo 1 '' 'ERROR:pip_audit._cli:Failed to install packages: No matching distribution found for no-such-pkg==1.0'
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  assert_output --partial "No matching distribution found"
  assert_output --partial "[not checked] pip-audit requirements.txt: no report - pip-audit exited 1 (error above)"
  refute_output --partial "[blocked]"
  assert_stderr --partial "Not checked: 1 check(s)"
}

@test "deps-audit with pip-audit skipping a dependency marks the audit not checked" {
  pip_audit_repo 0 '{"dependencies": [{"name": "requests", "version": "2.32.0", "vulns": []}, {"name": "inhouse", "skip_reason": "Dependency not found on PyPI and could not be audited: inhouse (1.0)"}], "fixes": []}'
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  assert_output --partial "pip-audit: no known vulnerabilities in requirements.txt"
  assert_output --partial "[not checked] pip-audit requirements.txt: 1 dependencies skipped (skip_reason in the JSON report above)"
  assert_stderr --partial "Not checked: 1 check(s)"
}

@test "deps-audit without a temp file for pip-audit's errors marks the audit not checked" {
  pip_audit_repo 0 '{"dependencies": [], "fixes": []}'
  # A failing mktemp on the scanner's PATH only: bats itself needs the real one.
  local fail="${BATS_TEST_TMPDIR}/failing-mktemp"
  mkdir "$fail"
  printf '#!/usr/bin/env bash\nexit 1\n' >"$fail/mktemp"
  chmod +x "$fail/mktemp"
  run --separate-stderr env -u VIRTUAL_ENV PATH="$fail:$PATH" "$SCAN" deps-audit
  assert_output --partial "[not checked] pip-audit requirements.txt: mktemp failed - no temp file for the pip-audit error"
  refute_output --partial "pip-audit: no known vulnerabilities"
}

# asset-drift only reports an adapted sibling, so a new scanner can meet one from before #318.
@test "deps-audit next to a sibling without pip_audit_requirements marks the audit not checked" {
  pip_audit_repo 0 '{"dependencies": [], "fixes": []}'
  local assets="${BATS_TEST_TMPDIR}/assets"
  mkdir "$assets"
  cp "$SCAN" "$assets/maintenance-scan.sh"
  # The current sibling minus pip_audit_requirements stands in for one from before #318.
  cp "$(dirname "$SCAN")/maintenance-scan-update-automation.sh" "$assets/"
  printf 'unset -f pip_audit_requirements\n' >>"$assets/maintenance-scan-update-automation.sh"
  run --separate-stderr env -u VIRTUAL_ENV "$assets/maintenance-scan.sh" deps-audit
  assert_success
  assert_output --partial "[not checked] pip-audit: maintenance-scan-update-automation.sh predates #318 - update it"
  refute_output --partial "command not found"
}

# #374: requirement files below the top level are audited too, each on its own.
# req_repo FILE... - pip_audit_repo's repo with requirements.txt replaced by FILEs.
req_repo() {
  rm requirements.txt
  local f
  for f; do
    mkdir -p "$(dirname "$f")"
    printf 'requests==2.0.0\n' >"$f"
  done
}

@test "deps-audit audits a top-level requirements.txt only once and nothing else, exit 0" {
  pip_audit_repo 0 '{"dependencies": [], "fixes": []}'
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  assert_output --partial "pip-audit: no known vulnerabilities in requirements.txt"
  run grep -c "uvx pip-audit" "$STUB_LOG"
  assert_output "1"
}

@test "deps-audit audits nested requirement files and skips vendored and fixture ones, exit 0" {
  pip_audit_repo 0 '{"dependencies": [], "fixes": []}'
  req_repo scripts/check_all.requirements.txt docs/requirements-docs.txt \
    vendor/lib/requirements.txt test/fixtures/requirements.txt
  git add scripts docs
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  refute_output --partial "[skipped] no DESCRIPTION"
  assert_output --partial "pip-audit: no known vulnerabilities in scripts/check_all.requirements.txt"
  assert_output --partial "pip-audit: no known vulnerabilities in docs/requirements-docs.txt"
  # Nested pins are tools, not a project environment: no outdated-packages block.
  assert_output --partial "[skipped] no pyproject.toml or top-level requirements.txt -> outdated Python packages"
  refute_output --partial "[blocked]"
  run cat "$STUB_LOG"
  assert_output --partial "uvx pip-audit -r scripts/check_all.requirements.txt --format json"
  assert_output --partial "uvx pip-audit -r docs/requirements-docs.txt --format json"
  refute_output --partial "vendor/"
  refute_output --partial "fixtures/"
}

@test "deps-audit with a nested requirement file and PyPI unreachable blocks it, never clean, exit 6" {
  pip_audit_repo 1 '' "requests.exceptions.ConnectionError: Max retries exceeded with url: /pypi/requests/2.0.0/json"
  req_repo scripts/check_all.requirements.txt
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "[blocked] pip-audit scripts/check_all.requirements.txt: unreachable - PyPI, OSV or package index (pip-audit error above)"
  refute_output --partial "no known vulnerabilities"
  assert_stderr --partial "Blocked: 1 check(s)"
}

@test "deps-audit with no requirement file at any depth runs no pip-audit and skips the package audit" {
  pip_audit_repo 0 '{"dependencies": [], "fixes": []}'
  req_repo vendor/lib/requirements.txt test/fixtures/requirements.txt
  printf 'requests\n' >notes.txt
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  assert_output --partial "[skipped] no DESCRIPTION, pyproject.toml or requirements*.txt -> R and Python package audit"
  refute_output --partial "pip-audit"
  run cat "$STUB_LOG"
  refute_output --partial "uvx"
}

@test "deps-audit with only nested requirement files and no uvx blocks pip-audit, exit 6" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo" || return
  mkdir scripts
  printf 'requests==2.0.0\n' >scripts/check_all.requirements.txt
  run --separate-stderr env -u VIRTUAL_ENV PATH="$(bare_path)" "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "[blocked] pip-audit: tool missing - uvx"
}

# A requirements.txt that uv export or pip-compile writes is often gitignored: still audited.
@test "deps-audit audits a gitignored top-level requirements.txt, never skips it, exit 0" {
  pip_audit_repo 0 '{"dependencies": [], "fixes": []}'
  printf 'requirements.txt\n' >.gitignore
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  assert_output --partial "pip-audit: no known vulnerabilities in requirements.txt"
  refute_output --partial "[skipped] no uv.lock or requirements*.txt"
  run cat "$STUB_LOG"
  assert_output --partial "uvx pip-audit -r requirements.txt --format json"
}

# A failing git ls-files must not read as "no nested requirement files".
@test "deps-audit with git ls-files failing marks the listing not checked and still audits requirements.txt" {
  pip_audit_repo 0 '{"dependencies": [], "fixes": []}'
  req_repo requirements.txt scripts/check_all.requirements.txt
  local real_git
  real_git="$(command -v git)"
  printf '#!/usr/bin/env bash\nfor a; do [ "$a" = ls-files ] && { echo "fatal: index file corrupt" >&2; exit 128; }; done\nexec "%s" "$@"\n' \
    "$real_git" >"${BATS_TEST_TMPDIR}/bin/git"
  chmod +x "${BATS_TEST_TMPDIR}/bin/git"
  run --separate-stderr env -u VIRTUAL_ENV "$SCAN" deps-audit
  assert_success
  assert_output --partial "[not checked] pip-audit: git ls-files failed - requirement files other than requirements.txt unlisted (git error on stderr)"
  assert_output --partial "pip-audit: no known vulnerabilities in requirements.txt"
  assert_stderr --partial "fatal: index file corrupt"
  run cat "$STUB_LOG"
  refute_output --partial "check_all"
}
