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
# (bash, git, dirname, cat, and grep, sort, uniq and sed for the mutation-survivors scope),
# so Rscript, python3, uv, uvx, jq and gh are missing.
bare_path() {
  local dir="${BATS_TEST_TMPDIR}/bare-bin" cmd
  mkdir -p "$dir"
  for cmd in bash git dirname cat grep sort uniq sed; do
    ln -sf "$(command -v "$cmd")" "$dir/$cmd"
  done
  echo "$dir"
}
