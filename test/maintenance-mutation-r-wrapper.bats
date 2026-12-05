#!/usr/bin/env bats
# maintenance-mutation-r (#237), the wrapper: find R and the pinned muttest, else install it
# from the checked CRAN tarball into a temporary library, pass the worker count, keep the
# driver's noise off stdout, hand its exit status on. Rscript, nproc and curl are stubs, so
# no test touches the network. The driver is tested in maintenance-mutation-r.bats.

setup() {
  load test_helper
  load scan_helper
  ASSETS="${REPO_ROOT}/plugins/repo-maintenance/assets"
  BACKEND="${ASSETS}/maintenance-mutation-r"
  BIN="${BATS_TEST_TMPDIR}/bin"
  mkdir -p "$BIN"
  export STUB_LOG STUB_DIR="$BATS_TEST_TMPDIR"
  : >"$STUB_LOG"
  unset R_LIBS
  # `-e` with install.packages is the install (prints STUB_INSTALL_LOG); any other `-e` is
  # the muttest check (exit STUB_HAS, after an install STUB_HAS_INSTALLED); a script call
  # is the driver: RECORDS WORKERS BUDGET FILE....
  cat >"${BIN}/Rscript" <<'STUB'
#!/usr/bin/env bash
if [ "$1" = -e ]; then
  case "$2" in
    *install.packages*)
      echo "install ${*:3}" >>"$STUB_LOG"
      touch "$STUB_DIR/installed"
      printf '%b' "${STUB_INSTALL_LOG:-}"
      exit 0
      ;;
  esac
  [ -f "$STUB_DIR/installed" ] && exit "${STUB_HAS_INSTALLED:-0}"
  exit "${STUB_HAS:-0}"
fi
echo "driver ${*:3}" >>"$STUB_LOG"
echo "driver R_LIBS=${R_LIBS:-}" >>"$STUB_LOG"
echo "noise on stdout"
printf '%b' "${STUB_RECORDS:-}" >"$2"
exit "${STUB_DRIVER:-0}"
STUB
  # curl logs its URL and writes tarball.tar.gz to the -o file; a URL that matches
  # STUB_CURL_FAIL fails.
  cat >"${BIN}/curl" <<'STUB'
#!/usr/bin/env bash
echo "curl ${*: -1}" >>"$STUB_LOG"
[[ -n ${STUB_CURL_FAIL:-} && ${*: -1} =~ $STUB_CURL_FAIL ]] && exit 22
cp "$STUB_DIR/tarball.tar.gz" "$3"
STUB
  printf '#!/usr/bin/env bash\necho 3\n' >"${BIN}/nproc"
  chmod +x "${BIN}/Rscript" "${BIN}/curl" "${BIN}/nproc"
  echo "stand-in tarball" >"${BATS_TEST_TMPDIR}/tarball.tar.gz"
  PATH="${BIN}:${PATH}"
}

backend() { "$BACKEND" "$@"; }

# backend_pinned_to_stub - a copy of the wrapper whose pin is the SHA-256 of the stand-in tarball.
backend_pinned_to_stub() {
  local sha
  sha="$({ sha256sum "${BATS_TEST_TMPDIR}/tarball.tar.gz" 2>/dev/null || shasum -a 256 "${BATS_TEST_TMPDIR}/tarball.tar.gz"; } | cut -d' ' -f1)"
  BACKEND="${BATS_TEST_TMPDIR}/maintenance-mutation-r"
  sed -E "s/^MUTTEST_SHA256=.*/MUTTEST_SHA256=\"$sha\"/" "${ASSETS}/maintenance-mutation-r" >"$BACKEND"
  chmod +x "$BACKEND"
}

@test "the pin names muttest 0.3.0, the SHA-256 of its CRAN tarball and CRAN itself" {
  run grep -E '^(MUTTEST_VERSION|MUTTEST_SHA256|CRAN)=' "$BACKEND"
  assert_line "MUTTEST_VERSION=0.3.0"
  assert_line 'MUTTEST_SHA256="e64fcd9d55aad317931076d1af241086bcdd6b0341287e0ff1bb6a984c963c77"'
  assert_line 'CRAN="https://cran.r-project.org"'
}

@test "no arguments: usage on stderr, exit 2" {
  run --separate-stderr backend
  assert_failure 2
  assert_output ""
}

@test "R missing: exit 6 with the reason first" {
  run --separate-stderr env PATH="$(bare_path)" "$BACKEND" 300 R/a.R
  assert_failure 6
  assert_line --index 0 --partial "Rscript not on PATH"
}

@test "muttest at the pinned version: no download; the driver gets workers, budget and files; records reach stdout, its noise stderr" {
  export STUB_RECORDS='count planned 4\n'
  run --separate-stderr backend 120 R/a.R R/b.R
  assert_success
  assert_output "count planned 4"
  assert_equal "$(head -n 1 "$STUB_LOG")" "driver 3 120 R/a.R R/b.R"
  refute grep -q '^curl\|^install' "$STUB_LOG"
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

@test "muttest missing: the checked CRAN tarball is installed into a temporary library the driver sees" {
  export STUB_HAS=1 STUB_RECORDS='count planned 1\n'
  backend_pinned_to_stub
  run --separate-stderr backend 120 R/a.R
  assert_success
  assert_output "count planned 1"
  run grep '^curl' "$STUB_LOG"
  assert_output "curl https://cran.r-project.org/src/contrib/muttest_0.3.0.tar.gz"
  run grep '^install' "$STUB_LOG"
  assert_output --regexp '^install /.+/muttest_0\.3\.0\.tar\.gz (/.+/lib) https://cran\.r-project\.org$'
  lib="$(sed -n 's/^install [^ ]* \([^ ]*\) .*/\1/p' "$STUB_LOG")"
  assert_equal "$(sed -n 's/^driver R_LIBS=//p' "$STUB_LOG")" "$lib"
  [ ! -e "$lib" ] # removed with the run
}

@test "a release no longer in src/contrib/ comes from Archive/" {
  export STUB_HAS=1 STUB_CURL_FAIL='contrib/muttest_'
  backend_pinned_to_stub
  run --separate-stderr backend 120 R/a.R
  assert_success
  run grep '^curl' "$STUB_LOG"
  assert_line --index 1 "curl https://cran.r-project.org/src/contrib/Archive/muttest/muttest_0.3.0.tar.gz"
}

@test "a failed download exits 6 and installs nothing" {
  export STUB_HAS=1 STUB_CURL_FAIL='muttest_'
  backend_pinned_to_stub
  run --separate-stderr backend 120 R/a.R
  assert_failure 6
  assert_equal "${lines[0]}" "muttest not installable (download failed)"
  refute grep -q '^install' "$STUB_LOG"
}

@test "a tarball that does not match the pinned SHA-256 exits 6 and R never sees it" {
  export STUB_HAS=1
  run --separate-stderr backend 120 R/a.R
  assert_failure 6
  assert_equal "${lines[0]}" "muttest not installable (checksum mismatch)"
  refute grep -q '^install\|^driver' "$STUB_LOG"
}

@test "a failed install exits 6 and names the missing system library, else the failed package" {
  export STUB_HAS=1 STUB_HAS_INSTALLED=1
  backend_pinned_to_stub
  for case in \
    "fs.c:3:10: fatal error: uv.h: No such file or directory|uv.h" \
    "/usr/bin/ld: cannot find -lgit2|libgit2" \
    "Configuration failed to find the libxml-2.0 library.|libxml-2.0" \
    "Warning: installation of package ‘treesitter’ had non-zero exit status|package treesitter" \
    "something else|install log on stderr"; do
    rm -f "${BATS_TEST_TMPDIR}/installed"
    export STUB_INSTALL_LOG="${case%%|*}\n"
    run --separate-stderr backend 120 R/a.R
    assert_failure 6
    assert_equal "${lines[0]}" "muttest not installable (${case##*|})"
    [[ "$stderr" == *"${case%%|*}"* ]]
  done
}
