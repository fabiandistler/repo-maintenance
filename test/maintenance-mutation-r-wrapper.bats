#!/usr/bin/env bats
# maintenance-mutation-r (#237), the wrapper: find R and the pinned muttest, pass
# the worker count, keep the driver's noise off stdout, hand its exit status on. Rscript and
# nproc are stubs. The driver is tested in maintenance-mutation-r.bats.

setup() {
  load test_helper
  load scan_helper
  ASSETS="${REPO_ROOT}/plugins/repo-maintenance/assets"
  BIN="${BATS_TEST_TMPDIR}/bin"
  mkdir -p "$BIN"
  export STUB_LOG
  : >"$STUB_LOG"
  # `-e` is the muttest check (exit STUB_HAS); a script call is the driver: RECORDS WORKERS
  # BUDGET FILE....
  cat >"${BIN}/Rscript" <<'STUB'
#!/usr/bin/env bash
[ "$1" = -e ] && exit "${STUB_HAS:-0}"
echo "driver ${*:3}" >>"$STUB_LOG"
echo "noise on stdout"
printf '%b' "${STUB_RECORDS:-}" >"$2"
exit "${STUB_DRIVER:-0}"
STUB
  printf '#!/usr/bin/env bash\necho 3\n' >"${BIN}/nproc"
  chmod +x "${BIN}/Rscript" "${BIN}/nproc"
  PATH="${BIN}:${PATH}"
}

backend() { "${ASSETS}/maintenance-mutation-r" "$@"; }

@test "no arguments: usage on stderr, exit 2" {
  run --separate-stderr backend
  assert_failure 2
  assert_output ""
}

@test "R missing: exit 6 with the reason first" {
  run --separate-stderr env PATH="$(bare_path)" "${ASSETS}/maintenance-mutation-r" 300 R/a.R
  assert_failure 6
  assert_line --index 0 --partial "Rscript not on PATH"
}

@test "muttest at the pinned version: the driver gets workers, budget and files; records reach stdout, its noise stderr" {
  export STUB_RECORDS='count planned 4\n'
  run --separate-stderr backend 120 R/a.R R/b.R
  assert_success
  assert_output "count planned 4"
  assert_equal "$(cat "$STUB_LOG")" "driver 3 120 R/a.R R/b.R"
  [[ "$stderr" == *"noise on stdout"* ]]
}

@test "driver exit 10 and 11 pass through with their reason lines" {
  for status in 10 11; do
    export STUB_DRIVER=$status STUB_RECORDS="reason $status\n"
    run --separate-stderr backend 120 R/a.R
    assert_failure "$status"
    assert_output "reason $status"
  done
}

@test "muttest missing or at another version: exit 6 with the reason first" {
  export STUB_HAS=1
  run --separate-stderr backend 120 R/a.R
  assert_failure 6
  assert_line --index 0 "muttest 0.3.0 not installed"
}
