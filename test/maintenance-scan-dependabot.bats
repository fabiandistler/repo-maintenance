#!/usr/bin/env bats
# maintenance-scan.sh deps-audit, Dependabot update runs (#146): with a Dependabot config
# and a github.com origin, the scanner reads the newest 3 completed update runs and the
# newest run's job through `gh api`. gh is stubbed: it answers from JSON fixtures and
# applies the scanner's --jq filter with jq, as gh does.

setup() {
  load test_helper
  load scan_helper
  GH_FIXTURES="${BATS_TEST_TMPDIR}/gh"
  mkdir -p "$GH_FIXTURES"
  DEP=dynamic/dependabot/dependabot-updates
}

# gh_stub - a gh that logs its arguments to $STUB_LOG and answers `gh api [--paginate]
# ENDPOINT --jq EXPR` from $GH_FIXTURES: runs.json, jobs.json or runners.json by
# endpoint. A missing fixture is an HTTP 403 (exit 1), as the proxy answers.
gh_stub() {
  mkdir -p "${BATS_TEST_TMPDIR}/bin"
  {
    printf '#!/usr/bin/env bash\nlog=%q\nfixtures=%q\n' "$STUB_LOG" "$GH_FIXTURES"
    cat <<'EOF'
echo "gh $*" >>"$log"
endpoint="" expr="."
while [ $# -gt 0 ]; do
  case "$1" in
    --jq) expr="$2" && shift ;;
    api | --paginate) ;;
    *) endpoint="$1" ;;
  esac
  shift
done
case "$endpoint" in
  */jobs) fixture=jobs.json ;;
  */actions/runs\?*) fixture=runs.json ;;
  */actions/runners) fixture=runners.json ;;
  *) fixture=unexpected ;;
esac
[ -f "$fixtures/$fixture" ] || { echo "gh: Forbidden (HTTP 403)" >&2 && exit 1; }
exec jq -r "$expr" "$fixtures/$fixture"
EOF
  } >"${BATS_TEST_TMPDIR}/bin/gh"
  chmod +x "${BATS_TEST_TMPDIR}/bin/gh"
  PATH="${BATS_TEST_TMPDIR}/bin:${PATH}"
}

# runs_fixture ID:PATH:CONCLUSION... - the completed dynamic runs, newest first.
runs_fixture() {
  local spec id path conclusion runs="" sep=""
  for spec in "$@"; do
    IFS=: read -r id path conclusion <<<"$spec"
    runs+="$sep{\"id\": $id, \"path\": \"$path\", \"status\": \"completed\", \"conclusion\": \"$conclusion\"}"
    sep=", "
  done
  printf '{"total_count": %s, "workflow_runs": [%s]}\n' "$#" "$runs" >"$GH_FIXTURES/runs.json"
}

# jobs_fixture RUNNER_ID LABEL - the newest run's one job.
jobs_fixture() {
  printf '{"total_count": 1, "jobs": [{"runner_id": %s, "labels": ["%s"], "steps": []}]}\n' \
    "$1" "$2" >"$GH_FIXTURES/jobs.json"
}

# dependabot_repo [ORIGIN] - a Git repo with .github/dependabot.yml and that origin.
dependabot_repo() {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo" || return
  git remote add origin "${1:-https://github.com/acme/widget.git}"
  mkdir .github
  : >.github/dependabot.yml
}

@test "newest 3 Dependabot runs all cancelled: a finding with N and the run IDs, exit 0" {
  dependabot_repo
  gh_stub
  runs_fixture 13:$DEP:cancelled 12:$DEP:cancelled 11:$DEP:cancelled 10:$DEP:success
  jobs_fixture 0 ubuntu-latest
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "[finding] Dependabot: the newest 3 update runs all ended cancelled (runs 13 12 11)"
  assert_output --partial "Dependabot is configured but not working"
  refute_output --partial "the update work belongs there"
  refute_output --partial "runner label"
  run cat "$STUB_LOG"
  assert_output --partial "gh api repos/acme/widget/actions/runs?event=dynamic&status=completed"
  assert_output --partial "gh api repos/acme/widget/actions/runs/13/jobs"
}

@test "newest Dependabot run succeeded: no finding, the configured line" {
  dependabot_repo git@github.com:acme/widget.git
  gh_stub
  runs_fixture 13:$DEP:success 12:$DEP:cancelled 11:$DEP:cancelled
  jobs_fixture 7 ubuntu-latest
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  refute_output --partial "[finding]"
  assert_output --partial "Renovate/Dependabot is configured - the update work belongs there."
  run cat "$STUB_LOG"
  assert_output --partial "gh api repos/acme/widget/actions/runs/13/jobs"
}

@test "job requests the label dependabot, no runner took it, no runner registered: the finding names the label" {
  dependabot_repo ssh://git@github.com/acme/widget
  gh_stub
  runs_fixture 13:$DEP:cancelled
  jobs_fixture 0 dependabot
  printf '{"total_count": 0, "runners": []}\n' >"$GH_FIXTURES/runners.json"
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "[finding] Dependabot: run 13 requested the runner label 'dependabot', which is not GitHub-hosted, and no runner took it (runner_id 0); no registered runner serves it"
  refute_output --partial "the newest 3 update runs"
  refute_output --partial "the update work belongs there"
}

@test "runners list unreadable: [not checked], the label finding and the cancelled-runs check still stand, exit 0" {
  dependabot_repo
  gh_stub
  runs_fixture 13:$DEP:cancelled 12:$DEP:cancelled 11:$DEP:cancelled
  jobs_fixture 0 dependabot
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "[finding] Dependabot: the newest 3 update runs all ended cancelled (runs 13 12 11)"
  assert_output --partial "[finding] Dependabot: run 13 requested the runner label 'dependabot', which is not GitHub-hosted, and no runner took it (runner_id 0)"
  refute_output --partial "no registered runner serves it"
  assert_output --partial "[not checked] Dependabot runners list: unreadable"
  assert_stderr --partial "Not checked: 1 check(s)"
  refute_stderr --partial "Blocked:"
}

@test "cancelled runs of other dynamic workflows are ignored" {
  dependabot_repo
  gh_stub
  local cq=dynamic/github-code-scanning/codeql
  runs_fixture 15:$cq:cancelled 14:$DEP:cancelled 13:$cq:cancelled 12:$cq:cancelled 11:$DEP:cancelled
  jobs_fixture 7 ubuntu-latest
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  refute_output --partial "[finding]"
  assert_output --partial "Renovate/Dependabot is configured - the update work belongs there."
  run cat "$STUB_LOG"
  assert_output --partial "actions/runs/14/jobs"
  refute_output --partial "actions/runs/15/jobs"
}

@test "no Dependabot config, or no GitHub origin: gh is never called" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  git remote add origin https://github.com/acme/widget.git
  : >renovate.json
  gh_stub
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "Renovate/Dependabot is configured - the update work belongs there."
  rm -rf "${BATS_TEST_TMPDIR}/repo"
  dependabot_repo https://gitlab.com/acme/widget.git
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "Renovate/Dependabot is configured - the update work belongs there."
  [ ! -s "$STUB_LOG" ]
}

@test "gh missing: the check is [blocked], the rest of deps-audit runs, exit 6" {
  dependabot_repo
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "[blocked] Dependabot update runs: tool missing - gh"
  assert_output --partial "Changelog sources for the risk assessment"
  assert_output --partial "Renovate/Dependabot is configured - the update work belongs there."
  assert_stderr --partial "Blocked: 1 check(s)"
}

@test "GitHub API unreachable: the check is [blocked] with gh's error above, exit 6" {
  dependabot_repo
  gh_stub
  run --separate-stderr "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "gh: Forbidden (HTTP 403)"
  assert_output --partial "[blocked] Dependabot update runs: unreachable - GitHub Actions API via gh"
  assert_output --partial "Changelog sources for the risk assessment"
  assert_stderr --partial "Blocked: 1 check(s)"
}

# #193 (mutant #29): a failed runs query is no finding, so the Automation line must not
# claim one.
@test "GitHub API unreachable: no 'configured but not working' line without a finding" {
  dependabot_repo
  gh_stub
  run --separate-stderr "$SCAN" deps-audit
  assert_failure 6
  refute_output --partial "[finding]"
  refute_output --partial "Dependabot is configured but not working"
  assert_output --partial "Renovate/Dependabot is configured - the update work belongs there."
}

# #193 (mutants #38, #40): no completed update run yet - nothing to judge, and no run ID
# to look up jobs for.
@test "zero completed Dependabot update runs: no finding, no jobs lookup, the configured line, exit 0" {
  dependabot_repo
  gh_stub
  runs_fixture
  jobs_fixture 0 dependabot
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  refute_output --partial "[finding]"
  refute_output --partial "[blocked]"
  refute_output --partial "Dependabot is configured but not working"
  assert_output --partial "Renovate/Dependabot is configured - the update work belongs there."
  refute_stderr --partial "unbound variable"
  assert_stderr ""
  run cat "$STUB_LOG"
  assert_output --partial "actions/runs?event=dynamic&status=completed"
  refute_output --partial "/jobs"
}

@test "jobs.md and the pre-stage notes in MAINTENANCE.md describe the Dependabot finding" {
  run grep -F '`[finding] Dependabot:`' "${REPO_ROOT}/plugins/repo-maintenance/skills/maintenance-run/references/jobs.md"
  assert_success
  run grep -F '`[finding] Dependabot:`' "${REPO_ROOT}/MAINTENANCE.md"
  assert_success
}
