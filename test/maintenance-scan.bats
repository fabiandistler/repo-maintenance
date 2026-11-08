#!/usr/bin/env bats
# maintenance-scan.sh (#52): the --help text, the exit codes 0 (scan ran),
# 2 (usage error), 3 (environment error) and 6 (a check blocked, #83, #96), and the
# test-flakiness job against temp Git repos. Needs git only: test-flakiness is a pure
# grep; deps-audit runs with python3, Rscript and uv stubbed or absent (which checks
# run or are blocked, not their findings - those are in tests/test_r_advisories.py);
# dead-exports runs with Rscript absent (blocked) and uvx stubbed or absent (which
# checks run or are blocked, not their candidates).
# In a repo with no DESCRIPTION, pyproject.toml or requirements.txt only dead-exports
# exits 3; test-flakiness and deps-audit's Renovate/Dependabot check still run.

setup() {
  load test_helper
  SCAN="${REPO_ROOT}/plugins/repo-maintenance/assets/maintenance-scan.sh"
  NOREPO="${BATS_TEST_TMPDIR}/no-git-here"
  mkdir -p "$NOREPO"
  STUB_LOG="${BATS_TEST_TMPDIR}/stub.log"
}

# stub CMD [STATUS] - put a CMD first on PATH that only logs its arguments to
# $STUB_LOG and exits with STATUS (default 0).
stub() {
  mkdir -p "${BATS_TEST_TMPDIR}/bin"
  printf '#!/usr/bin/env bash\necho "%s $*" >>"%s"\nexit %s\n' "$1" "$STUB_LOG" "${2:-0}" >"${BATS_TEST_TMPDIR}/bin/$1"
  chmod +x "${BATS_TEST_TMPDIR}/bin/$1"
  PATH="${BATS_TEST_TMPDIR}/bin:${PATH}"
}

# bare_path - print a PATH directory holding only what the scanner itself runs
# (bash, git, dirname, cat), so Rscript, python3, uv and uvx are missing.
bare_path() {
  local dir="${BATS_TEST_TMPDIR}/bare-bin" cmd
  mkdir -p "$dir"
  for cmd in bash git dirname cat; do
    ln -sf "$(command -v "$cmd")" "$dir/$cmd"
  done
  echo "$dir"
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

@test "deps-audit without DESCRIPTION/pyproject.toml/requirements.txt defers to a configured Dependabot" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  mkdir .github
  : >.github/dependabot.yml
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "Renovate/Dependabot is configured - the update work belongs there."
}

# Every Renovate and Dependabot config location deps-audit must recognize (#102).
@test "deps-audit defers to Dependabot and Renovate in every config location they read" {
  local f
  for f in .github/dependabot.yaml \
    renovate.json renovate.jsonc renovate.json5 \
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

# uvx_stub PROBE_STATUS RUN_STATUS - a uvx that exits PROBE_STATUS for `<tool> --version`
# and RUN_STATUS for any other call, logging its arguments to $STUB_LOG.
uvx_stub() {
  mkdir -p "${BATS_TEST_TMPDIR}/bin"
  printf '#!/usr/bin/env bash\necho "uvx $*" >>"%s"\n[ "${2:-}" = "--version" ] && exit %s\nexit %s\n' \
    "$STUB_LOG" "$1" "$2" >"${BATS_TEST_TMPDIR}/bin/uvx"
  chmod +x "${BATS_TEST_TMPDIR}/bin/uvx"
  PATH="${BATS_TEST_TMPDIR}/bin:${PATH}"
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
  cp "$SCAN" scripts/
  stub python3
  stub Rscript
  run --separate-stderr scripts/maintenance-scan.sh deps-audit
  assert_failure 6
  assert_output --partial "[blocked] OSV CRAN advisories: tool missing - maintenance-r-advisories.py or maintenance-new-deps.py next to the scanner"
  assert_stderr --partial "Blocked: 1 check(s) could not run in this environment (exit 6):"
  run cat "$STUB_LOG"
  refute_output --partial "python3"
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
}

@test "deps-audit in a uv.lock repo without uv exits 6 for the outdated and audit checks" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  : >uv.lock
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" deps-audit
  assert_failure 6
  assert_output --partial "[blocked] uv pip list --outdated: tool missing - uv"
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

@test "deps-audit in a Python repo with nothing to audit skips the vulnerability scan, exit 0" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  stub uv
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "[skipped] no uv.lock or requirements.txt -> vulnerability scan"
  refute_output --partial "[blocked]"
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
