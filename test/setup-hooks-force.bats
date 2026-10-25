#!/usr/bin/env bats
# A conflicting prek.toml must not shadow the YAML that setup-hooks.sh writes
# with --force. Offline: a fake prek records which commands the script runs and
# fails if either one would still see the TOML.

setup() {
  load test_helper
  mkdir -p "${BATS_TEST_TMPDIR}/bin"
  cat >"${BATS_TEST_TMPDIR}/bin/prek" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ ! -e prek.toml && -s .pre-commit-config.yaml ]] || exit 1
printf '%s\n' "$1" >>prek-calls
EOF
  chmod +x "${BATS_TEST_TMPDIR}/bin/prek"
  PATH="${BATS_TEST_TMPDIR}/bin:${PATH}"
  ORIGINAL_TOML="${BATS_TEST_TMPDIR}/original.toml"
  printf 'repos = []\n' >"$ORIGINAL_TOML"
}

# python_repo_with_toml DIR - a Python repo whose active config is prek.toml.
python_repo_with_toml() {
  new_repo "$1"
  printf '[project]\nname = "probe"\n' >"$1/pyproject.toml"
  cp "$ORIGINAL_TOML" "$1/prek.toml"
}

@test "without --force an existing prek.toml is refused (exit 4) and left untouched" {
  python_repo_with_toml "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  run "$SETUP_HOOKS" --no-install
  assert_failure 4
  cmp prek.toml "$ORIGINAL_TOML"
  [ ! -e .pre-commit-config.yaml ]
  [ ! -e prek-calls ]
}

@test "--force replaces prek.toml and both prek commands see the generated YAML" {
  python_repo_with_toml "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'repos: []\n' >.pre-commit-config.yaml
  run "$SETUP_HOOKS" --force
  assert_success
  [ ! -e prek.toml ]
  grep -q 'id: ruff-check' .pre-commit-config.yaml
  run cat prek-calls
  assert_output "$(printf 'update\ninstall')"
}

@test "--force --no-install replaces prek.toml and runs only prek update" {
  python_repo_with_toml "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  run "$SETUP_HOOKS" --force --no-install
  assert_success
  [ ! -e prek.toml ]
  grep -q 'id: ruff-check' .pre-commit-config.yaml
  run cat prek-calls
  assert_output "update"
}

@test "an unsupported project keeps its prek.toml even with --force (exit 5)" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  cp "$ORIGINAL_TOML" prek.toml
  run "$SETUP_HOOKS" --force --no-install
  assert_failure 5
  cmp prek.toml "$ORIGINAL_TOML"
  [ ! -e .pre-commit-config.yaml ]
  [ ! -e prek-calls ]
}

@test "a failed replacement write leaves the active prek.toml for recovery" {
  python_repo_with_toml "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  mkdir .pre-commit-config.yaml
  run "$SETUP_HOOKS" --force --no-install
  assert_failure
  cmp prek.toml "$ORIGINAL_TOML"
  [ ! -e prek-calls ]
}
