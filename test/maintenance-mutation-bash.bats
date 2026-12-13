#!/usr/bin/env bats
# Bash backend contract (#239): see maintenance-scan-mutation.sh. The tests need git and jq
# and use PATH stubs for bashtion, bats, curl and uname to avoid network calls.

setup() {
  load test_helper
  load scan_helper
  BACKEND="${REPO_ROOT}/plugins/repo-maintenance/assets/maintenance-mutation-bash"
  STUB_DIR="${BATS_TEST_TMPDIR}/stub"
  mkdir -p "$STUB_DIR" "${BATS_TEST_TMPDIR}/bin"
  export STUB_LOG STUB_DIR
  new_repo "${BATS_TEST_TMPDIR}/repo" src/foo.sh test/foo.bats
  cd "${BATS_TEST_TMPDIR}/repo" || return 1
  stub_bashtion
  stub bats
  mutants_for src/foo.sh 4
  report_for src/foo.sh 4 0 0 0
}

# stub_bashtion answers --version, --list and runs on PATH from mutants_for and report_for.
stub_bashtion() {
  cat >"${BATS_TEST_TMPDIR}/bin/bashtion" <<'EOF'
#!/usr/bin/env bash
echo "bashtion $*" >>"$STUB_LOG"
for arg in "$@"; do
  [ "$prev" = --target ] && target="$arg"
  prev="$arg"
done
key="$STUB_DIR/${target//\//_}"
case " $* " in
  *" --version "*) echo "bashtion version ${STUB_VERSION:-0.2.0}" ;;
  *" --list "*) echo "Target: $target (generated $(cat "$key.n") AST mutants)"; exit "${STUB_LIST_EXIT:-0}" ;;
  *)
    [ ! -f "$key.red" ] || { echo "error: baseline test suite failed before mutation testing" >&2; exit 1; }
    [ -f "$key.json" ] && cat "$key.json" || { echo "error: mutation run failed" >&2; exit 1; } ;;
esac
EOF
  chmod +x "${BATS_TEST_TMPDIR}/bin/bashtion"
}

# sandbox_red FILE - bashtion's own baseline of FILE fails in its sandbox.
sandbox_red() { : >"${STUB_DIR}/${1//\//_}.red"; }

# mutants_for FILE N - what `bashtion --list --target FILE` reports.
mutants_for() { echo "$2" >"${STUB_DIR}/${1//\//_}.n"; }

# report_for FILE KILLED TIMEOUT SURVIVED ERRORS - JSON with survivor key<i> on line 10+i (-gt to -ge).
report_for() {
  jq -n --arg file "$1" --argjson killed "$2" --argjson timeout "$3" --argjson survived "$4" --argjson errors "$5" '{
    total_mutants: ($killed + $timeout + $survived + $errors), killed: $killed, timeout: $timeout,
    survived: $survived, uncovered: 0, errors: $errors,
    survived_mutants: [range(0; $survived) | {
      key: "key\(.)", status: "SURVIVED", file_path: $file, line: (10 + .), category: "TEST_BIN_OP",
      description: "replace -gt with -ge in [",
      unified_diff: "--- a/\($file)\n+++ b/\($file)\n@@ -1,2 +1,2 @@\n x\n-  [ \"$1\" -gt 0 ]\n+  [ \"$1\" -ge 0 ]\n"}]
  }' >"${STUB_DIR}/${1//\//_}.json"
}

# backend BUDGET FILE... - the backend with the stubs first on PATH.
backend() { PATH="${BATS_TEST_TMPDIR}/bin:${PATH}" "$BACKEND" "$@"; }

# archive_with_stub - a release archive holding the stub as `bashtion`; prints its SHA-256.
archive_with_stub() {
  tar -czf "${BATS_TEST_TMPDIR}/release.tar.gz" -C "${BATS_TEST_TMPDIR}/bin" bashtion
  sha256sum "${BATS_TEST_TMPDIR}/release.tar.gz" | cut -d' ' -f1
}

# stub_curl - a curl that logs its arguments and writes release.tar.gz to the -o file.
stub_curl() {
  cat >"${BATS_TEST_TMPDIR}/bin/curl" <<'EOF'
#!/usr/bin/env bash
echo "curl $*" >>"$STUB_LOG"
[[ $2 == -o && -f "$STUB_DIR/../release.tar.gz" ]] || exit 22
cp "$STUB_DIR/../release.tar.gz" "$3"
EOF
  chmod +x "${BATS_TEST_TMPDIR}/bin/curl"
}

# backend_pinned_to SHA - a copy of the backend whose pins are all SHA, for a stub archive.
backend_pinned_to() {
  BACKEND="${BATS_TEST_TMPDIR}/maintenance-mutation-bash"
  sed -E "s/^(BASHTION_SHA256_[a-z]+_[a-z0-9]+)=.*/\\1=\"$1\"/" \
    "${REPO_ROOT}/plugins/repo-maintenance/assets/maintenance-mutation-bash" >"$BACKEND"
  chmod +x "$BACKEND"
}

@test "the pin names release v0.2.0 and one SHA-256 per archive" {
  run grep -c -E '^BASHTION_SHA256_(linux|darwin)_(amd64|arm64)="[0-9a-f]{64}"$' "$BACKEND"
  assert_output 4
  run grep -E '^BASHTION_VERSION=|^BASHTION_URL=' "$BACKEND"
  assert_line 'BASHTION_VERSION="0.2.0"'
  assert_line --partial 'github.com/noissefnoc/bashtion/releases/download/v${BASHTION_VERSION}'
}

@test "the bashtion on PATH at the pinned version is used without a download; counts, a timeout apart from the kills, and each survivor are reported" {
  stub_curl
  mutants_for src/foo.sh 10
  report_for src/foo.sh 7 1 2 0
  run --separate-stderr backend 300 src/foo.sh
  assert_success
  refute grep -q '^curl' "$STUB_LOG"
  assert_equal "$(grep '^count' <<<"$output" | tr '\n' ',')" \
    "count planned 10,count filtered 0,count assertion 7,count crash 0,count timeout 1,count tool-error 0,count survived 2,"
  assert_equal "$(grep -c '^finding' <<<"$output")" 2
  assert_line "$(printf 'finding\tsrc/foo.sh\t10\tTEST_BIN_OP\treplace -gt with -ge in [: -[ "$1" -gt 0 ] +[ "$1" -ge 0 ]\tmutant key key0 of bashtion 0.2.0; apply the change in a copy of the tree: bats test/foo.bats must fail')"
}

@test "bashtion gets the flags of the toolchain decision (#187), .github in its sandboxes, the mapped tests and ten times the baseline as timeout, rounded up" {
  printf '#!/usr/bin/env bash\nsleep 0.5\n' >"${BATS_TEST_TMPDIR}/bin/bats"
  run --separate-stderr backend 300 src/foo.sh
  assert_success
  run grep -E '^bashtion --target' "$STUB_LOG"
  assert_output --regexp '^bashtion --target src/foo\.sh --test test/foo\.bats --bats bats --no-coverage --no-cache --workspace-include \.github --jobs [0-9]+ --timeout (5|6)s --format json -q$'
  printf 'unset EPOCHREALTIME\nEPOCHREALTIME=1.000000\n' >"$STUB_DIR/fixed-clock"
  BASH_ENV="$STUB_DIR/fixed-clock" run --separate-stderr backend 300 src/foo.sh
  assert_success
  grep -q -e ' --timeout 1s ' "$STUB_LOG"
}

@test "the repo's own bats-core is preferred over the one on PATH" {
  mkdir -p test/bats/bats-core/bin
  printf '#!/usr/bin/env bash\necho "submodule bats $*" >>"$STUB_LOG"\n' >test/bats/bats-core/bin/bats
  chmod +x test/bats/bats-core/bin/bats
  run --separate-stderr backend 300 src/foo.sh
  assert_success
  grep -q -e '--bats test/bats/bats-core/bin/bats ' "$STUB_LOG"
  grep -q '^submodule bats test/foo.bats$' "$STUB_LOG"
}

@test "the tests of a source are the Bats files whose name, minus test_ or test-, starts with its stem" {
  mkdir -p test/bats/bats-core/test tests/unit
  touch test/foo-extra.bats test/test_foo.bats tests/unit/test-foo.bats test/bar.bats test/xfoo.bats test/bats/bats-core/test/foo.bats
  run --separate-stderr backend 300 src/foo.sh
  assert_success
  grep -q -e '--test test/foo-extra.bats,test/foo.bats,test/test_foo.bats,tests/unit/test-foo.bats --bats ' "$STUB_LOG"
}

@test "red baseline suites for every source with tests exit 10 with the first as reason and run no mutant" {
  touch src/bar.sh test/bar.bats src/untested.sh
  mutants_for src/bar.sh 3
  mutants_for src/untested.sh 2
  stub bats 1
  run --separate-stderr backend 300 src/foo.sh src/untested.sh src/bar.sh
  assert_failure 10
  assert_equal "${lines[0]}" "baseline suite red: src/foo.sh"
  refute grep -q -- '--format json' "$STUB_LOG"
}

@test "a source whose tests are red is deferred as red with the reason on stderr; the others run in the budget it leaves (#289)" {
  touch src/red.sh test/red.bats
  mutants_for src/red.sh 8
  mutants_for src/foo.sh 6
  report_for src/foo.sh 6 0 0 0
  cat >"${BATS_TEST_TMPDIR}/bin/bats" <<'EOF'
#!/usr/bin/env bash
echo "bats $*" >>"$STUB_LOG"
[[ " $* " != *" test/red.bats "* ]] || { echo "not ok 1 prek not on PATH"; exit 1; }
EOF
  run --separate-stderr backend 10 src/red.sh src/foo.sh
  assert_success
  assert_line "count planned 6"
  assert_line "count assertion 6"
  assert_line "deferred-red src/red.sh"
  refute_line "deferred src/red.sh"
  refute_output --partial "baseline suite red"
  assert_stderr --partial "baseline suite red: src/red.sh"
  assert_stderr --partial "prek not on PATH"
  grep -q '^bashtion --target src/foo.sh ' "$STUB_LOG"
  refute grep -q '^bashtion --target src/red.sh ' "$STUB_LOG"
}

@test "a source whose suite is red only in bashtion's sandbox is deferred as red, its mutants given back; the others still run (#289)" {
  touch src/sandboxed.sh test/sandboxed.bats
  mutants_for src/sandboxed.sh 5
  sandbox_red src/sandboxed.sh
  mutants_for src/foo.sh 6
  report_for src/foo.sh 6 0 0 0
  run --separate-stderr backend 300 src/sandboxed.sh src/foo.sh
  assert_success
  assert_line "count planned 6"
  assert_line "count assertion 6"
  assert_line "deferred-red src/sandboxed.sh"
  refute_output --partial "baseline suite red"
  assert_stderr --partial "baseline test suite failed before mutation testing"
  assert_stderr --partial "baseline suite red in bashtion's sandbox: src/sandboxed.sh (deferred)"
}

@test "bashtion's stderr is complete before the sandbox check reads it, even with a slow tee, and no wait error is printed (#302)" {
  sandbox_red src/foo.sh
  touch src/bar.sh test/bar.bats
  mutants_for src/bar.sh 3
  report_for src/bar.sh 3 0 0 0
  # A tee that writes late: a backend that streams through tee without waiting for it
  # misses the sandbox line and exits 11.
  printf '#!/usr/bin/env bash\nsleep 1\nexec %q "$@"\n' "$(command -v tee)" >"${BATS_TEST_TMPDIR}/bin/tee"
  chmod +x "${BATS_TEST_TMPDIR}/bin/tee"
  run --separate-stderr backend 300 src/foo.sh src/bar.sh
  assert_success
  assert_line "deferred-red src/foo.sh"
  refute_output --partial "bashtion run failed"
  assert_stderr --partial "baseline test suite failed before mutation testing"
  refute_stderr --partial "not a pid or valid job spec"
}

@test "a suite red in bashtion's sandbox for every source exits 10 with the first as reason" {
  sandbox_red src/foo.sh
  run --separate-stderr backend 300 src/foo.sh
  assert_failure 10
  assert_equal "${lines[0]}" "baseline suite red: src/foo.sh"
}

@test "a red suite with every other source deferred for the budget exits 10, not 11 (#383)" {
  touch src/big.sh test/big.bats
  mutants_for src/foo.sh 4
  mutants_for src/big.sh 20
  stub bats 1
  run --separate-stderr backend 10 src/foo.sh src/big.sh
  assert_failure 10
  assert_equal "${lines[0]}" "baseline suite red: src/foo.sh"
  sandbox_red src/foo.sh
  stub bats
  run --separate-stderr backend 10 src/foo.sh src/big.sh
  assert_failure 10
  assert_equal "${lines[0]}" "baseline suite red: src/foo.sh"
}

@test "main delegates to a planning and a run step; one helper defers red suites and one exit 10 names them (#383)" {
  run sed -n '/^main() {$/,/^}$/p' "$BACKEND"
  assert_line '  plan_mutants "$@" || return'
  assert_line '  run_mutants || return'
  refute_output --partial 'for file in "$@"'
  run grep -c ' red+=(' "$BACKEND"
  assert_output 1
  run grep -c 'defer_red "$file"' "$BACKEND"
  assert_output 2
  run grep -c 'echo "baseline suite red: $first_red"' "$BACKEND"
  assert_output 1
}

@test "no bats anywhere exits 10" {
  rm "${BATS_TEST_TMPDIR}/bin/bats"
  run --separate-stderr env PATH="${BATS_TEST_TMPDIR}/bin:$(dirname "$(command -v jq)"):$(dirname "$(command -v bash)")" "$BACKEND" 300 src/foo.sh
  assert_failure 10
  assert_equal "${lines[0]}" "baseline suite missing: no bats-core in test/bats/bats-core or on PATH"
}

@test "a source without a mapped Bats file is filtered as no-test, not run" {
  git rm -q test/foo.bats
  mutants_for src/foo.sh 6
  run --separate-stderr backend 300 src/foo.sh
  assert_success
  assert_line "count planned 6"
  assert_line "count filtered 6"
  assert_line "filtered no-test 6"
  refute_output --partial "finding"
  refute grep -q -- '--format json' "$STUB_LOG"
}

@test "whole files that do not fit the budget are deferred; one that fits is still run" {
  touch src/big.sh src/small.sh src/zero.sh test/big.bats test/small.bats test/zero.bats
  mutants_for src/foo.sh 6
  mutants_for src/big.sh 20
  mutants_for src/small.sh 3
  mutants_for src/zero.sh 0
  report_for src/foo.sh 6 0 0 0
  report_for src/small.sh 3 0 0 0
  run --separate-stderr backend 10 src/foo.sh src/big.sh src/zero.sh src/small.sh
  assert_success
  assert_line "count planned 9"
  assert_line "count assertion 9"
  assert_line "deferred src/big.sh"
  refute_output --partial "deferred src/small.sh"
}

@test "a first file that alone exceeds the budget exits 11 and names it" {
  mutants_for src/foo.sh 20
  run --separate-stderr backend 10 src/foo.sh
  assert_failure 11
  assert_equal "${lines[0]}" "no file fits the budget of 10 mutants: src/foo.sh needs 20"
}

@test "a bashtion run that prints no report exits 11" {
  rm "$STUB_DIR/src_foo.sh.json"
  run --separate-stderr backend 300 src/foo.sh
  assert_failure 11
  assert_equal "${lines[0]}" "bashtion run failed: src/foo.sh"
}

@test "a failed or malformed mutant listing exits 11 and names the source" {
  STUB_LIST_EXIT=1 run --separate-stderr backend 300 src/foo.sh
  assert_failure 11
  assert_output "bashtion listing failed or malformed: src/foo.sh"
  mutants_for src/foo.sh invalid
  run --separate-stderr backend 300 src/foo.sh
  assert_failure 11
  assert_output "bashtion listing failed or malformed: src/foo.sh"
  refute grep -q -- '--format json' "$STUB_LOG"
}

@test "an errored mutant is counted as a tool error, whether bashtion reports a number or a list" {
  mutants_for src/foo.sh 5
  report_for src/foo.sh 3 0 1 1
  run --separate-stderr backend 300 src/foo.sh
  assert_line "count tool-error 1"
  jq '.errors = ["mutant 5: sandbox failed"]' "${STUB_DIR}/src_foo.sh.json" >"${STUB_DIR}/list.json"
  mv "${STUB_DIR}/list.json" "${STUB_DIR}/src_foo.sh.json"
  run --separate-stderr backend 300 src/foo.sh
  assert_line "count tool-error 1"
}

@test "another bashtion version on PATH is replaced by the pinned download, checked against the SHA-256 in the script" {
  stub_curl
  backend_pinned_to "$(archive_with_stub)"
  printf '#!/usr/bin/env bash\necho "bashtion version 0.1.1"\n' >"${BATS_TEST_TMPDIR}/bin/bashtion"
  run --separate-stderr backend 300 src/foo.sh
  assert_success
  assert_line "count assertion 4"
  run grep -E '^curl ' "$STUB_LOG"
  assert_output --regexp 'https://github\.com/noissefnoc/bashtion/releases/download/v0\.2\.0/bashtion_0\.2\.0_(linux|darwin)_(amd64|arm64)\.tar\.gz'
}

@test "a download that does not match the pinned SHA-256 exits 6 and is never run" {
  stub_curl
  archive_with_stub >/dev/null
  rm "${BATS_TEST_TMPDIR}/bin/bashtion" # the backend has to install it
  PATH="${BATS_TEST_TMPDIR}/bin:${PATH}" run --separate-stderr "$BACKEND" 300 src/foo.sh
  assert_failure 6
  assert_equal "${lines[0]}" "bashtion 0.2.0 not installable: checksum mismatch"
  refute grep -q '^bashtion' "$STUB_LOG"
}

@test "a download that fails exits 6" {
  rm "${BATS_TEST_TMPDIR}/bin/bashtion" # the backend has to install it
  stub_curl
  run --separate-stderr backend 300 src/foo.sh
  assert_failure 6
  assert_equal "${lines[0]}" "bashtion 0.2.0 not installable: download failed"
}

@test "a platform without a pinned archive exits 6" {
  rm "${BATS_TEST_TMPDIR}/bin/bashtion" # the backend has to install it
  printf '#!/usr/bin/env bash\necho Plan9\n' >"${BATS_TEST_TMPDIR}/bin/uname"
  chmod +x "${BATS_TEST_TMPDIR}/bin/uname"
  run --separate-stderr backend 300 src/foo.sh
  assert_failure 6
  assert_equal "${lines[0]}" "bashtion 0.2.0 not installable: no pinned archive for plan9"
}

@test "behind the scanner: the summary line and the finding come out of the real contract checks" {
  SCANNER_DIR="${BATS_TEST_TMPDIR}/scanner"
  mkdir -p "$SCANNER_DIR"
  cp "$SCAN" "$(dirname "$SCAN")/maintenance-scan-mutation.sh" "$BACKEND" "$SCANNER_DIR"
  mutants_for src/foo.sh 10
  report_for src/foo.sh 7 1 2 0
  PATH="${BATS_TEST_TMPDIR}/bin:${PATH}" run --separate-stderr "${SCANNER_DIR}/maintenance-scan.sh" mutation-survivors
  assert_success
  assert_line --regexp '^\[mutation\] bash: planned 10 \| assertion 7 \| crash 0 \| timeout 1 \| tool-error 0 \| survived 2 \| filtered 0 \| elapsed [0-9]+s$'
  assert_line "[finding] bash src/foo.sh:10 TEST_BIN_OP"
  assert_line --partial "mutant key key0"
}

@test "behind the scanner: a red suite is printed as such and deferred, apart from a budget deferral (#289)" {
  SCANNER_DIR="${BATS_TEST_TMPDIR}/scanner"
  mkdir -p "$SCANNER_DIR"
  cp "$SCAN" "$(dirname "$SCAN")/maintenance-scan-mutation.sh" "$BACKEND" "$SCANNER_DIR"
  mkdir -p test
  printf '#!/usr/bin/env bash\n' >src/red.sh
  printf '@test x { true; }\n' >test/red.bats
  git add -A
  git commit -qm red
  mutants_for src/red.sh 3
  sandbox_red src/red.sh
  PATH="${BATS_TEST_TMPDIR}/bin:${PATH}" run --separate-stderr "${SCANNER_DIR}/maintenance-scan.sh" mutation-survivors
  assert_success
  assert_line "[mutation] deferred (baseline suite red): src/red.sh"
  assert_line "[mutation] deferred: src/red.sh"
  refute_line "[mutation] deferred: src/foo.sh"
}

@test "an incomplete Bats file listing is not treated as a valid test suite" {
  cat >"${BATS_TEST_TMPDIR}/bin/find" <<'STUB'
#!/usr/bin/env bash
printf 'test/foo.bats\n'
echo "find: could not read test directory" >&2
exit 1
STUB
  chmod +x "${BATS_TEST_TMPDIR}/bin/find"
  run --separate-stderr backend 300 src/foo.sh
  assert_failure 11
  assert_output "Bats test discovery failed"
  assert_stderr --partial "could not read test directory"
  refute grep -q -- '--format json' "$STUB_LOG"
}
