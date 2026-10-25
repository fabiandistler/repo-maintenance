#!/usr/bin/env bats
# A user's lint configuration must not change the repository's baseline, and
# the repository keeps Ruff's default rules (#60). Runs offline. Needs `ruff`
# on PATH; scripts/maintenance-baseline.sh supplies its pinned version.

setup() {
  load test_helper
  command -v ruff >/dev/null ||
    fail "ruff not on PATH; scripts/maintenance-baseline.sh runs this with the pinned version"
  mkdir -p "${BATS_TEST_TMPDIR}/clean" "${BATS_TEST_TMPDIR}/strict/ruff"
  printf '[lint]\nextend-select = ["D"]\n' >"${BATS_TEST_TMPDIR}/strict/ruff/ruff.toml"
  cd "$REPO_ROOT" || return 1
}

# lint_status_and_report NAME RUFF-ARGS... - runs `ruff check` with JSON output
# into NAME.json and records its exit status in NAME.status; exit 1 means
# findings, anything above means Ruff could not evaluate the repository.
lint_status_and_report() {
  local name="$1"
  shift
  local status=0
  ruff check --no-cache --output-format json "$@" >"${BATS_TEST_TMPDIR}/${name}.json" || status=$?
  [ "$status" -le 1 ] || fail "Ruff could not evaluate the repository (${name})"
  printf '%s\n' "$status" >"${BATS_TEST_TMPDIR}/${name}.status"
}

@test "user Ruff settings cannot change the repository's lint results" {
  XDG_CONFIG_HOME="${BATS_TEST_TMPDIR}/clean" lint_status_and_report clean .
  XDG_CONFIG_HOME="${BATS_TEST_TMPDIR}/strict" lint_status_and_report strict .
  cmp "${BATS_TEST_TMPDIR}/clean.status" "${BATS_TEST_TMPDIR}/strict.status"
  cmp "${BATS_TEST_TMPDIR}/clean.json" "${BATS_TEST_TMPDIR}/strict.json"
}

@test "the repository's own files keep Ruff's default lint results" {
  XDG_CONFIG_HOME="${BATS_TEST_TMPDIR}/clean" lint_status_and_report clean .
  # git ls-files lists this repository's files only, not the vendored
  # submodules that ruff.toml excludes; --isolated ignores ruff.toml.
  local own_python_files=() own_python_file
  while IFS= read -r own_python_file; do
    own_python_files+=("$own_python_file")
  done < <(git ls-files -- '*.py' '*.pyi')
  lint_status_and_report default --isolated "${own_python_files[@]}"
  cmp "${BATS_TEST_TMPDIR}/clean.status" "${BATS_TEST_TMPDIR}/default.status"
  cmp "${BATS_TEST_TMPDIR}/clean.json" "${BATS_TEST_TMPDIR}/default.json"
}
