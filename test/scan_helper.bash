# Shared setup for the maintenance-scan*.bats files: the scanner path, a directory
# outside any Git repo, the stub log, and the stubs. Load it from setup() after
# test_helper with `load scan_helper`.

# shellcheck disable=SC2034 # used by the test files that load this helper
SCAN="${REPO_ROOT}/plugins/repo-maintenance/assets/maintenance-scan.sh"
NOREPO="${BATS_TEST_TMPDIR}/no-git-here"
mkdir -p "$NOREPO"
STUB_LOG="${BATS_TEST_TMPDIR}/stub.log"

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

# uvx_stub PROBE_STATUS RUN_STATUS - a uvx that exits PROBE_STATUS for `<tool> --version`
# and RUN_STATUS for any other call, logging its arguments to $STUB_LOG.
uvx_stub() {
  mkdir -p "${BATS_TEST_TMPDIR}/bin"
  printf '#!/usr/bin/env bash\necho "uvx $*" >>"%s"\n[ "${2:-}" = "--version" ] && exit %s\nexit %s\n' \
    "$STUB_LOG" "$1" "$2" >"${BATS_TEST_TMPDIR}/bin/uvx"
  chmod +x "${BATS_TEST_TMPDIR}/bin/uvx"
  PATH="${BATS_TEST_TMPDIR}/bin:${PATH}"
}
