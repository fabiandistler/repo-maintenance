#!/usr/bin/env bats
# maintenance-scan.sh run from the plugin's assets in a target repo that was never
# bootstrapped (#311): no MAINTENANCE.md, no scripts/ copies, no asset lock. This is how an
# ad-hoc job (#310) runs every scanner job. Each job finds its siblings next to the plugin's
# scanner, and a missing tool is [blocked] with exit 6. Needs git only: python3, Rscript, uv,
# uvx and jq are stubbed or left off PATH (bare_path), except dead-exports, whose __all__
# check runs on the real python3.

setup() {
  load test_helper
  load scan_helper
  ASSETS="$(dirname "$SCAN")"
  new_repo "${BATS_TEST_TMPDIR}/target"
  cd "${BATS_TEST_TMPDIR}/target" || return 1
  assert_unbootstrapped
}

# commit_files FILE... - commit each FILE with a one-line body.
commit_files() {
  local file
  for file in "$@"; do
    mkdir -p "$(dirname "$file")"
    echo "# ${file}" >"$file"
  done
  git add -A
  git commit -qm change
}

# stale_vendored_copies - a scripts/ folder with every sibling the scanner can call, each of
# which only logs "vendored NAME": a stale copy in the target repo must never answer.
stale_vendored_copies() {
  local name
  mkdir -p scripts
  for name in maintenance-r-advisories.py maintenance-new-deps.py maintenance-scan-update-automation.sh \
    maintenance-scan-mutation.sh maintenance-mutation-r maintenance-mutation-python maintenance-mutation-bash; do
    printf '#!/usr/bin/env bash\necho "vendored %s" >>"%s"\nexit 0\n' "$name" "$STUB_LOG" >"scripts/$name"
    chmod +x "scripts/$name"
  done
}

# assert_unbootstrapped - the target repo has none of the files a bootstrap writes.
assert_unbootstrapped() {
  local path
  for path in MAINTENANCE.md scripts/maintenance-scan.sh maintenance/assets.lock; do
    [[ ! -e "$path" ]] || fail "bootstrapped fixture: ${path} exists"
  done
}

@test "deps-audit from the plugin calls the plugin's R advisories helper and update-automation check" {
  printf 'Package: poppler\nImports: gh\n' >DESCRIPTION
  stub python3
  stub Rscript
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  assert_output --partial "Neither Renovate nor Dependabot is configured."
  run cat "$STUB_LOG"
  assert_output --partial "python3 ${ASSETS}/maintenance-r-advisories.py"
}

@test "deps-audit from the plugin with R and python3 missing exits 6 with [blocked] lines" {
  printf 'Package: poppler\n' >DESCRIPTION
  echo '{}' >renv.lock
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" deps-audit
  assert_failure 6
  assert_line "[blocked] renv::vulns(): tool missing - Rscript"
  assert_line "[blocked] OSV CRAN advisories: tool missing - python3"
  assert_stderr --partial "could not run in this environment (exit 6)"
}

@test "dead-exports from the plugin lists a dead __all__ export" {
  echo '[project]' >pyproject.toml
  mkdir pkg
  printf '__all__ = ["unused_name"]\n' >pkg/__init__.py
  git add -A
  git commit -qm exports
  run --separate-stderr "$SCAN" dead-exports
  assert_success
  assert_output --partial "- unused_name  (pkg/__init__.py)"
}

@test "dead-exports from the plugin with python3 missing exits 6 with a [blocked] line" {
  echo 'requests' >requirements.txt
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" dead-exports
  assert_failure 6
  assert_line "[blocked] Python __all__ exports: tool missing - python3"
}

@test "test-flakiness from the plugin scans the target's tests, and skips cleanly without any" {
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" test-flakiness
  assert_success
  assert_stderr --partial "[skipped] no tests/ or test/ directory"
  mkdir tests
  printf 'Sys.sl''eep(1)\n' >tests/test-wait.R
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" test-flakiness
  assert_success
  assert_output --partial "tests/test-wait.R:1:"
}

@test "mutation-survivors from the plugin runs the plugin's backends; each missing tool is [blocked], exit 6" {
  commit_files lib/a.py lib/b.sh R/c.R
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" mutation-survivors
  assert_failure 6
  assert_line "[blocked] bash: tool missing - jq"
  assert_line "[blocked] r: R not installed (Rscript not on PATH)"
  assert_line --regexp '^\[blocked\] python: tool missing'
  refute_output --partial "[not checked]"
  refute_output --partial "next to the scanner"
}

@test "a stale vendored copy in the target repo never answers for the plugin's scanner" {
  stale_vendored_copies
  printf 'Package: poppler\n' >DESCRIPTION
  commit_files lib/b.sh
  stub python3
  stub Rscript
  run --separate-stderr "$SCAN" deps-audit
  assert_success
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" mutation-survivors
  assert_failure 6
  touch "$STUB_LOG"
  run grep vendored "$STUB_LOG"
  assert_failure
}
