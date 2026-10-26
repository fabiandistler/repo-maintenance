#!/usr/bin/env bats
# maintenance-baseline.sh: the argument handling only. A full run would run
# this suite again from inside itself; the `baseline` CI job covers it.

setup() {
  load test_helper
  BASELINE="${REPO_ROOT}/scripts/maintenance-baseline.sh"
}

@test "--help prints the usage and the check count, exit 0" {
  run --separate-stderr "$BASELINE" --help
  assert_success
  assert_output --partial "Usage: scripts/maintenance-baseline.sh"
  assert_output --partial "Runs the 8 baseline checks"
}

@test "an unknown argument exits 2 and points to --help" {
  run --separate-stderr "$BASELINE" --verbose
  assert_failure 2
  assert_stderr "Unknown argument: --verbose (see --help)"
  assert_output ""
}

@test "missing Bats submodules exit 3 with the init command" {
  cd "$BATS_TEST_TMPDIR"
  run --separate-stderr "$BASELINE"
  assert_failure 3
  assert_stderr "test/bats/bats-core/bin/bats missing: run git submodule update --init"
}
