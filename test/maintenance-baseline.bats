#!/usr/bin/env bats
# maintenance-baseline.sh: the argument handling and the version lookup, with
# stubbed tools. A full run would run this suite again from inside itself; the
# `baseline` CI job covers it.

setup() {
  load test_helper
  BASELINE="${REPO_ROOT}/scripts/maintenance-baseline.sh"
}

@test "--help prints the usage and the check count, exit 0" {
  run --separate-stderr "$BASELINE" --help
  assert_success
  assert_output --partial "Usage: scripts/maintenance-baseline.sh"
  assert_output --partial "Runs the 8 baseline checks"
}

@test "an unknown argument exits 2 and points to --help" {
  run --separate-stderr "$BASELINE" --verbose
  assert_failure 2
  assert_stderr "Unknown argument: --verbose (see --help)"
  assert_output ""
}

@test "missing Bats submodules exit 3 with the init command" {
  cd "$BATS_TEST_TMPDIR"
  run --separate-stderr "$BASELINE"
  assert_failure 3
  assert_stderr "test/bats/bats-core/bin/bats missing: run git submodule update --init"
}

# fake_checkout - a working directory that passes the environment checks:
# stub Bats submodule files, uv, uvx, git and python3 stubs on PATH that log
# their arguments to $TOOL_LOG and succeed, and a jq stub whose --version prints
# JQ_VERSION (default jq-1.7.1).
fake_checkout() {
  cd "$BATS_TEST_TMPDIR" || return
  mkdir -p test/bats/bats-core/bin test/bats/bats-support test/bats/bats-assert stub-bin
  touch test/bats/bats-core/bin/bats test/bats/bats-support/load.bash test/bats/bats-assert/load.bash
  TOOL_LOG="$BATS_TEST_TMPDIR/tools.log"
  export TOOL_LOG
  for tool in uv uvx git python3; do
    printf '#!/usr/bin/env bash\necho "%s $*" >>"$TOOL_LOG"\n' "$tool" >"stub-bin/$tool"
    chmod +x "stub-bin/$tool"
  done
  printf '#!/usr/bin/env bash\necho "%s"\n' "${JQ_VERSION:-jq-1.7.1}" >stub-bin/jq
  chmod +x stub-bin/jq
  PATH="$BATS_TEST_TMPDIR/stub-bin:$PATH"
}

# hook_config - a .pre-commit-config.yaml with ruff and shellcheck-py revs.
hook_config() {
  printf '%s\n' 'repos:' \
    '  - repo: https://github.com/astral-sh/ruff-pre-commit' '    rev: v0.17.2' \
    '  - repo: https://github.com/shellcheck-py/shellcheck-py' '    rev: v0.11.0.1-1' \
    >.pre-commit-config.yaml
}

@test "jq 1.6 exits 3 and names jq, the found version and the minimum 1.7 (#216)" {
  JQ_VERSION=jq-1.6 fake_checkout
  hook_config
  run --separate-stderr "$BASELINE"
  assert_failure 3
  assert_stderr "jq jq-1.6 found, jq >= 1.7 needed: the CI runners have 1.7, and older releases differ in edge cases."
  assert_output ""
  [ ! -e "$TOOL_LOG" ] || fail "checks ran under jq 1.6: $(cat "$TOOL_LOG")"
}

@test "a jq without a release version exits 3" {
  JQ_VERSION=jq-master fake_checkout
  hook_config
  run --separate-stderr "$BASELINE"
  assert_failure 3
  assert_stderr --partial "jq jq-master found, jq >= 1.7 needed"
}

@test "jq 1.7 and later run all checks as before (#216)" {
  local version
  for version in jq-1.7 jq-1.7.1 jq-1.8.1 jq-1.10 jq-2.0; do
    JQ_VERSION=$version fake_checkout
    hook_config
    run --separate-stderr "$BASELINE"
    assert_success
    assert_output --partial "baseline: 8/8 passed"
  done
}

@test "ruff and shellcheck-py versions come from the hook revs" {
  fake_checkout
  cat >.pre-commit-config.yaml <<'EOF'
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v9.8.7
    hooks:
      - id: ruff-check
  - repo: https://github.com/shellcheck-py/shellcheck-py
    rev: 'v1.2.3.4-2'
    hooks:
      - id: shellcheck
EOF
  run --separate-stderr "$BASELINE"
  assert_success
  assert_line "PASS  ruff 9.8.7"
  run cat "$TOOL_LOG"
  assert_line --regexp '^uvx .* ruff@9\.8\.7 check \.$'
  assert_line --regexp '^uvx .* --from shellcheck-py==1\.2\.3\.4 shellcheck '
  assert_line --partial "--with ruff==9.8.7"
}

@test "a missing ruff hook rev exits 3 and names the hook repo" {
  fake_checkout
  cat >.pre-commit-config.yaml <<'EOF'
repos:
  - repo: https://github.com/shellcheck-py/shellcheck-py
    rev: v0.11.0.1-1
    hooks:
      - id: shellcheck
EOF
  run --separate-stderr "$BASELINE"
  assert_failure 3
  assert_stderr "No rev for https://github.com/astral-sh/ruff-pre-commit in .pre-commit-config.yaml: the baseline takes that tool's version from the hook."
  assert_output ""
}

@test "zizmor audits the repo's own workflow and Dependabot config, not only the shipped gates (#110)" {
  fake_checkout
  cat >.pre-commit-config.yaml <<'EOF2'
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.17.2
  - repo: https://github.com/shellcheck-py/shellcheck-py
    rev: v0.11.0.1-1
EOF2
  run --separate-stderr "$BASELINE"
  assert_success
  run grep "zizmor@" "$TOOL_LOG"
  assert_output --partial " .github/workflows/ .github/dependabot.yml"
}

@test "every pinned tool is exempt from a user's uv cooldown (exclude-newer)" {
  fake_checkout
  cat >.pre-commit-config.yaml <<'EOF2'
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.17.2
  - repo: https://github.com/shellcheck-py/shellcheck-py
    rev: v0.11.0.1-1
EOF2
  run --separate-stderr "$BASELINE"
  assert_success
  local package pin_line
  for package in ruff shellcheck-py zizmor actionlint-py prek pytest; do
    # The log line that installs the pinned package, by `pkg@` or `pkg==`.
    pin_line=$(grep -E "(^| )(--from |--with )?${package}(@|==)[0-9]" "$TOOL_LOG" | head -1)
    [ -n "$pin_line" ] || fail "no uv or uvx call pins ${package}"
    [[ " $pin_line " == *" --exclude-newer-package ${package}=false "* ]] ||
      fail "the call that pins ${package} does not exempt it from the cooldown: ${pin_line}"
  done
}

@test "the gate's hooks job takes prek's version from this script, not a second pin (#98)" {
  local gate="${REPO_ROOT}/.github/workflows/maintenance-gate.yml"
  run grep -E 'prek@[0-9]' "$gate"
  assert_failure
  run grep -F "sed -n 's/^PREK=//p' scripts/maintenance-baseline.sh" "$gate"
  assert_success
  run grep -E '^PREK=[0-9]' "$BASELINE"
  assert_success
}

@test "the unittest call gets MAINTENANCE_BASELINE_PYTEST with the pinned pytest, so a missing pytest fails there (#333)" {
  fake_checkout
  hook_config
  # This uv stub also logs the variable that tests/test_mutation_python_pytest.py reads.
  printf '#!/usr/bin/env bash\necho "uv MAINTENANCE_BASELINE_PYTEST=${MAINTENANCE_BASELINE_PYTEST-unset} $*" >>"$TOOL_LOG"\n' >stub-bin/uv
  run --separate-stderr "$BASELINE"
  assert_success
  local pytest_pin
  pytest_pin=$(sed -n 's/^PYTEST=//p' "$BASELINE")
  run grep -F -- "-m unittest " "$TOOL_LOG"
  assert_output --partial "uv MAINTENANCE_BASELINE_PYTEST=${pytest_pin} run "
  run grep -F -- "bats-core/bin/bats" "$TOOL_LOG"
  assert_output --partial "uv MAINTENANCE_BASELINE_PYTEST=unset run "
}

@test "the pytest pin is at least 9.0.3, the fix for CVE-2025-71176, and the suite's run line names it (#465)" {
  local pytest_pin
  pytest_pin=$(sed -n 's/^PYTEST=//p' "$BASELINE")
  run printf '%s\n' "9.0.3" "$pytest_pin"
  run sort -V <<<"$output"
  assert_line --index 0 "9.0.3"
  run grep -F -- "--with pytest==${pytest_pin} " "${REPO_ROOT}/tests/test_mutation_python_pytest.py"
  assert_success
}
