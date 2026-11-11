#!/usr/bin/env bats
# maintenance-scan.sh (#52): the --help text, the exit codes 0 (scan ran),
# 2 (usage error), 3 (environment error) and 6 (a check blocked, #83, #96), and the
# dead-exports and test-flakiness jobs against temp Git repos. Needs git only:
# test-flakiness is a pure grep; dead-exports runs with Rscript absent (blocked) and
# uvx stubbed or absent (which checks run or are blocked, not their candidates).
# deps-audit is in maintenance-scan-deps-audit.bats and maintenance-scan-dependabot.bats.
# In a repo with no DESCRIPTION, pyproject.toml or requirements.txt only dead-exports
# exits 3; test-flakiness and deps-audit's Renovate/Dependabot check still run.

setup() {
  load test_helper
  load scan_helper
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

@test "--help documents exit 6 for a blocked check and points to the plugin-wide table" {
  cd "$NOREPO"
  run --separate-stderr "$SCAN" --help
  assert_success
  assert_output --partial "6  blocked: a required tool is missing or a data source is unreachable"
  assert_output --partial 'Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md'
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

@test "dead-exports without DESCRIPTION/pyproject.toml/requirements.txt exits 3 naming the markers" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  echo "not an R or Python package" >README.md
  run --separate-stderr "$SCAN" dead-exports
  assert_failure 3
  assert_stderr --partial "No DESCRIPTION, pyproject.toml or requirements.txt"
}

# The no-package fixtures below split each scanner trigger into concatenated quotes,
# so a test-flakiness scan of this repository does not report them.

@test "test-flakiness without DESCRIPTION/pyproject.toml/requirements.txt scans test/, not vendored Bats" {
  local fetch='cu''rl http''s://example.invalid'
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  mkdir -p test/bats/bats-core/lib test/test_helper/bats-assert
  printf '%s/vendored-core\n' "$fetch" >test/bats/bats-core/lib/net.bash
  printf '%s/vendored-assert\n' "$fetch" >test/test_helper/bats-assert/net.bash
  printf '%s/own-test\n' "$fetch" >test/own.bats
  run --separate-stderr "$SCAN" test-flakiness
  assert_success
  assert_output --partial "test/own.bats:1:$fetch/own-test"
  refute_output --partial "vendored"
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

@test "dead-exports in a requirements.txt-only repo passes the package guard and runs the Python checks" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'requests\n' >requirements.txt
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" dead-exports
  assert_failure 6
  assert_output --partial "[blocked] vulture: tool missing - uvx"
}

@test "dead-exports with uvx unable to fetch vulture and ruff blocks both, exit 6, runs neither" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  uvx_stub 1 0
  run --separate-stderr "$SCAN" dead-exports
  assert_failure 6
  assert_output --partial "[blocked] vulture: unreachable - PyPI via uvx"
  assert_output --partial "[blocked] ruff F822: unreachable - PyPI via uvx"
  assert_output --partial "Required evidence per removal"
  assert_stderr --partial "Blocked: 2 check(s)"
  run cat "$STUB_LOG"
  assert_output --partial "uvx vulture --version"
  assert_output --partial "uvx ruff --version"
  refute_output --partial "--min-confidence"
  refute_output --partial "--select F822"
}

@test "dead-exports with vulture and ruff reachable runs both; their findings never fail the scan" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  uvx_stub 0 3
  run --separate-stderr "$SCAN" dead-exports
  assert_success
  refute_output --partial "[blocked]"
  run cat "$STUB_LOG"
  assert_output --partial "uvx vulture . --min-confidence 80"
  assert_output --partial "uvx ruff check --select F822 ."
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

@test "dead-exports in an R package without R exits 6 and still prints the evidence list" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\n' >DESCRIPTION
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" dead-exports
  assert_failure 6
  assert_output --partial "[blocked] R exports: tool missing - Rscript"
  assert_output --partial "Required evidence per removal"
  assert_stderr --partial "Blocked: 1 check(s)"
}

@test "SKILL.md, jobs.md and the plugin README describe exit 6 as the scanner does" {
  local plugin="${REPO_ROOT}/plugins/repo-maintenance"
  local skill="$plugin/skills/maintenance-run"
  run grep -F "**Blocked scan (scanner exit 6).**" "$skill/SKILL.md"
  assert_success
  run grep -F 'title `Maintenance scan blocked: <tool or source>`' "$skill/SKILL.md"
  assert_success
  run grep -F '`[blocked]` (exit 6)' "$skill/references/jobs.md"
  assert_success
  run grep -Fx "## Exit codes" "$plugin/README.md"
  assert_success
  run grep -Fx "| 6 | blocked: a tool is missing or a source is unreachable |" "$plugin/README.md"
  assert_success
}
