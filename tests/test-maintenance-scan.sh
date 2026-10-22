#!/usr/bin/env bash
# Acceptance test for the maintenance-scan script (issue #52): --help text,
# the exit codes 0 (scan ran), 2 (usage error), 3 (environment error) and the
# test-flakiness job against temp git repos. Needs git only (test-flakiness is
# a pure grep; deps-audit and dead-exports need R/Python tooling and are not
# exercised here).

set -euo pipefail

usage() {
  cat <<'EOF'
Usage: tests/test-maintenance-scan.sh
Checks maintenance-scan.sh's --help text, its exit codes 0, 2 and 3 and the
test-flakiness job in temp git repos (also one plain directory outside git).
Needs git. Takes no arguments.
Exit codes:
  0  all checks passed
  1  at least one check failed
  2  unknown argument
  3  environment: git not on PATH
EOF
}

case "${1:-}" in
  "") ;;
  -h | --help)
    usage
    exit 0
    ;;
  *)
    echo "Unknown argument: $1 (see --help)" >&2
    exit 2
    ;;
esac

command -v git >/dev/null 2>&1 || {
  echo "git not on PATH." >&2
  exit 3
}

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCAN="${REPO_ROOT}/plugins/repo-maintenance/assets/maintenance-scan.sh"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
failures=0

check() {
  local label="$1"
  shift
  if "$@"; then
    echo "ok   - $label"
  else
    echo "FAIL - $label" >&2
    failures=$((failures + 1))
  fi
}

status=0
out=""
err=""
run_scan() {
  set +e
  out="$(cd "$1" && "$SCAN" "${2:-}" 2>"$WORK/err")"
  status=$?
  err="$(cat "$WORK/err")"
  set -e
}

exit_is() { test "$status" -eq "$1"; }
stdout_has() { printf '%s\n' "$out" | grep -qF -- "$1"; }
stdout_empty() { test -z "$out"; }
stderr_has() { printf '%s\n' "$err" | grep -qF -- "$1"; }

new_repo() {
  mkdir -p "$1"
  git init -q "$1"
  git -C "$1" config user.email test@example.com
  git -C "$1" config user.name test
}

check "scan script is executable" test -x "$SCAN"

NOREPO="${WORK}/no-git-here"
mkdir -p "$NOREPO"
run_scan "$NOREPO" --help
check "--help exits 0" exit_is 0
check "--help prints Usage:" stdout_has "Usage: scripts/maintenance-scan.sh"
check "--help lists the three jobs" stdout_has "test-flakiness"
check "--help is silent on stderr" test -z "$err"

run_scan "$NOREPO" security
check "unknown job exits 2" exit_is 2
check "unknown job points to --help" stderr_has "Unknown job: security (see --help)"

run_scan "$NOREPO"
check "missing job exits 2" exit_is 2
check "missing job points to --help" stderr_has "Run with --help"

run_scan "$NOREPO" test-flakiness
check "outside a git repo exits 3" exit_is 3

NOPKG="${WORK}/repo-without-package"
new_repo "$NOPKG"
echo "not an R or Python package" >"$NOPKG/README.md"
run_scan "$NOPKG" test-flakiness
check "repo without DESCRIPTION/pyproject.toml/requirements.txt exits 3" exit_is 3
check "exit 3 names the missing markers" stderr_has "No DESCRIPTION, pyproject.toml or requirements.txt"

R_REPO="${WORK}/r-repo"
new_repo "$R_REPO"
printf 'Package: poppler\n' >"$R_REPO/DESCRIPTION"
mkdir -p "$R_REPO/tests"
printf 'test_that("time", {\n  expect_silent(Sys.time())\n})\n' >"$R_REPO/tests/test-that.R"
run_scan "$R_REPO" test-flakiness
check "R repo with tests/: scan exits 0" exit_is 0
check "R repo with tests/: finds the time candidate" stdout_has "tests/test-that.R"

PY_REPO="${WORK}/py-repo"
new_repo "$PY_REPO"
printf '[project]\nname = "popcorn"\n' >"$PY_REPO/pyproject.toml"
mkdir -p "$PY_REPO/tests"
printf 'def test_uses_network():\n    import requests  # noqa\n    return requests.get("https://example.invalid")\n' >"$PY_REPO/tests/test_net.py"
run_scan "$PY_REPO" test-flakiness
check "Python repo: scan exits 0" exit_is 0
check "Python repo: finds the network candidate" stdout_has "requests"

REQ_REPO="${WORK}/requirements-repo"
new_repo "$REQ_REPO"
printf 'requests\n' >"$REQ_REPO/requirements.txt"
mkdir -p "$REQ_REPO/tests"
printf 'import random  # noqa\n' >"$REQ_REPO/tests/test_rng.py"
run_scan "$REQ_REPO" test-flakiness
check "requirements.txt-only repo passes the package gate" exit_is 0
check "requirements.txt-only repo: greps tests/" stdout_has "test_rng.py"

PY_NOTESTS="${WORK}/py-repo-no-tests"
new_repo "$PY_NOTESTS"
printf '[project]\nname = "popcorn"\n' >"$PY_NOTESTS/pyproject.toml"
run_scan "$PY_NOTESTS" test-flakiness
check "no tests/ directory: scan exits 0" exit_is 0
check "no tests/ directory: notes the skip on stderr" stderr_has "[skipped] no tests/ or test/ directory"
check "no tests/ directory: stdout stays empty" stdout_empty

if [[ $failures -gt 0 ]]; then
  echo "${failures} check(s) failed." >&2
  exit 1
fi
echo "All checks passed."
