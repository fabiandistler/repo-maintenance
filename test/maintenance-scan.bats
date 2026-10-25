#!/usr/bin/env bats
# maintenance-scan.sh (#52): the --help text, the exit codes 0 (scan ran),
# 2 (usage error) and 3 (environment error), and the test-flakiness job against
# temp Git repos. Needs git only: test-flakiness is a pure grep; deps-audit and
# dead-exports need R/Python tooling and are not exercised here.

setup() {
  load test_helper
  SCAN="${REPO_ROOT}/plugins/repo-maintenance/assets/maintenance-scan.sh"
  NOREPO="${BATS_TEST_TMPDIR}/no-git-here"
  mkdir -p "$NOREPO"
}

@test "scan script is executable" {
  [ -x "$SCAN" ]
}

@test "--help prints the usage with the three jobs, exit 0, silent stderr" {
  cd "$NOREPO"
  run --separate-stderr "$SCAN" --help
  assert_success
  assert_output --partial "Usage: scripts/maintenance-scan.sh"
  assert_output --partial "test-flakiness"
  assert_stderr ""
}

@test "unknown job exits 2 and points to --help" {
  cd "$NOREPO"
  run --separate-stderr "$SCAN" security
  assert_failure 2
  assert_stderr --partial "Unknown job: security (see --help)"
}

@test "missing job exits 2 and points to --help" {
  cd "$NOREPO"
  run --separate-stderr "$SCAN"
  assert_failure 2
  assert_stderr --partial "Run with --help"
}

@test "outside a Git repo exits 3" {
  cd "$NOREPO"
  run --separate-stderr "$SCAN" test-flakiness
  assert_failure 3
}

@test "repo without DESCRIPTION/pyproject.toml/requirements.txt exits 3 naming the markers" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  echo "not an R or Python package" >README.md
  run --separate-stderr "$SCAN" test-flakiness
  assert_failure 3
  assert_stderr --partial "No DESCRIPTION, pyproject.toml or requirements.txt"
}

@test "R repo with tests/: finds the time candidate" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\n' >DESCRIPTION
  mkdir tests
  printf 'test_that("time", {\n  expect_silent(Sys.time())\n})\n' >tests/test-that.R
  run --separate-stderr "$SCAN" test-flakiness
  assert_success
  assert_output --partial "tests/test-that.R"
}

@test "Python repo: finds the network candidate" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  mkdir tests
  printf 'def test_uses_network():\n    import requests  # noqa\n    return requests.get("https://example.invalid")\n' >tests/test_net.py
  run --separate-stderr "$SCAN" test-flakiness
  assert_success
  assert_output --partial "requests"
}

@test "requirements.txt-only repo passes the package gate and greps tests/" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'requests\n' >requirements.txt
  mkdir tests
  printf 'import random  # noqa\n' >tests/test_rng.py
  run --separate-stderr "$SCAN" test-flakiness
  assert_success
  assert_output --partial "test_rng.py"
}

@test "no tests/ directory: exit 0, skip noted on stderr, stdout empty" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  run --separate-stderr "$SCAN" test-flakiness
  assert_success
  assert_stderr --partial "[skipped] no tests/ or test/ directory"
  assert_output ""
}

@test "test-flakiness skips vendored Bats libraries but scans the repo's own tests" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  mkdir -p test/bats/bats-core/lib test/test_helper/bats-assert
  printf 'curl https://example.invalid/vendored-core\n' >test/bats/bats-core/lib/net.bash
  printf 'curl https://example.invalid/vendored-assert\n' >test/test_helper/bats-assert/net.bash
  printf 'curl https://example.invalid/own-test\n' >test/own.bats
  run --separate-stderr "$SCAN" test-flakiness
  assert_success
  assert_output --partial "test/own.bats"
  refute_output --partial "vendored"
}
