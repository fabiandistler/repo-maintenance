#!/usr/bin/env bats
# maintenance-scan.sh deps-audit, Python vulnerabilities in a uv.lock repo whose scan runs
# in the CI workflow maintenance-deps-audit.yml (#193, #443): the scanner reads the newest
# completed scheduled run through `gh api` and never reports the CI scan as covered when
# nothing shows that run exists.

setup() {
  load test_helper
  load scan_helper
  GH_RUNS="${BATS_TEST_TMPDIR}/gh-runs.json"
}

# ci_audit_repo [ORIGIN] - a uv.lock repo with the CI workflow and that origin (default a
# github.com one; "none" for no origin), with uv stubbed.
ci_audit_repo() {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo" || return
  [ "${1:-}" = none ] || git remote add origin "${1:-https://github.com/acme/widget.git}"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  : >uv.lock
  mkdir -p .github/workflows
  : >.github/workflows/maintenance-deps-audit.yml
  stub uv
}

# gh_stub - a gh that logs its arguments to $STUB_LOG and answers `gh api ENDPOINT --jq
# EXPR` with jq on $GH_RUNS; without that file it fails with an HTTP 404, as for a
# workflow GitHub does not know.
gh_stub() {
  mkdir -p "${BATS_TEST_TMPDIR}/bin"
  {
    printf '#!/usr/bin/env bash\nlog=%q\nruns=%q\n' "$STUB_LOG" "$GH_RUNS"
    cat <<'EOF'
echo "gh $*" >>"$log"
expr="."
while [ $# -gt 0 ]; do
  [ "$1" = --jq ] && expr="$2" && shift
  shift
done
[ -f "$runs" ] || { echo "gh: Not Found (HTTP 404)" >&2 && exit 1; }
exec jq -r "$expr" "$runs"
EOF
  } >"${BATS_TEST_TMPDIR}/bin/gh"
  chmod +x "${BATS_TEST_TMPDIR}/bin/gh"
  PATH="${BATS_TEST_TMPDIR}/bin:${PATH}"
}

@test "CI audit: the newest scheduled run is read through REST and printed with its date and conclusion" {
  ci_audit_repo
  gh_stub
  printf '{"total_count": 1, "workflow_runs": [{"id": 42, "created_at": "2026-12-14T05:00:00Z", "conclusion": "success", "html_url": "https://github.com/acme/widget/actions/runs/42"}]}\n' >"$GH_RUNS"
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "Scanned in CI (uv audit, workflow maintenance-deps-audit)."
  assert_output --partial "Latest scheduled run: 42, created 2026-12-14T05:00:00Z, conclusion success (https://github.com/acme/widget/actions/runs/42)"
  refute_output --partial "[blocked]"
  refute_output --partial "[not checked]"
  run cat "$STUB_LOG"
  assert_output --partial "gh api repos/acme/widget/actions/workflows/maintenance-deps-audit.yml/runs?event=schedule&status=completed&per_page=1"
  refute_output --partial "gh run list"
  refute_output --partial "uv audit"
}

@test "CI audit: a failed scheduled run's conclusion is printed, not hidden" {
  ci_audit_repo
  gh_stub
  printf '{"workflow_runs": [{"id": 7, "created_at": "2026-12-07T05:00:00Z", "conclusion": "failure", "html_url": "u"}]}\n' >"$GH_RUNS"
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "Latest scheduled run: 7, created 2026-12-07T05:00:00Z, conclusion failure (u)"
}

@test "CI audit: a failed gh query is [blocked] with gh's error above, exit 6" {
  ci_audit_repo
  gh_stub
  run --separate-stderr "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "gh: Not Found (HTTP 404)"
  assert_output --partial "[blocked] uv audit in CI: unreachable - GitHub Actions API via gh (gh error above)"
  assert_output --partial "Changelog sources for the risk assessment"
  assert_stderr --partial "Blocked: 1 check(s)"
}

@test "CI audit: no completed scheduled run is [not checked], never a silent pass" {
  ci_audit_repo
  gh_stub
  printf '{"total_count": 0, "workflow_runs": []}\n' >"$GH_RUNS"
  run --separate-stderr "$SCAN" deps-audit
  assert_output --partial "[not checked] uv audit in CI: no completed scheduled run of maintenance-deps-audit.yml found"
  assert_stderr --partial "Not checked: 1 check(s)"
  refute_output --partial "Latest scheduled run"
}

@test "CI audit: a gh that exits 0 with no output is [not checked]" {
  ci_audit_repo
  stub gh
  run --separate-stderr "$SCAN" deps-audit
  assert_output --partial "[not checked] uv audit in CI: no completed scheduled run of maintenance-deps-audit.yml found"
}

@test "CI audit: without gh the check is [blocked] as tool missing, exit 6" {
  ci_audit_repo
  run --separate-stderr env PATH="${BATS_TEST_TMPDIR}/bin:$(bare_path)" "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "Scanned in CI (uv audit, workflow maintenance-deps-audit)."
  assert_output --partial "[blocked] uv audit in CI: tool missing - gh"
  refute_output --partial "command not found"
  run cat "$STUB_LOG"
  refute_output --partial "uv audit"
}

@test "CI audit: an origin off github.com is [skipped] without calling gh" {
  local origin
  for origin in none https://gitlab.com/acme/widget.git; do
    rm -rf "${BATS_TEST_TMPDIR}/repo" "$STUB_LOG"
    ci_audit_repo "$origin"
    stub gh
    run --separate-stderr "$SCAN" deps-audit
    assert_success
    assert_output --partial "[skipped] uv audit in CI: origin is not a github.com URL - no scheduled run to read"
    [ ! -s "$STUB_LOG" ] || ! grep -q '^gh ' "$STUB_LOG" || fail "gh called for origin $origin"
  done
}
