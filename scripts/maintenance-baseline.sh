#!/usr/bin/env bash
# maintenance-baseline - the baseline from MAINTENANCE.md, with pinned tool versions.
# Run by maintenance runs before and after a change, and by the `baseline` job in
# .github/workflows/maintenance-gate.yml. Versions are pinned so a tool release
# cannot turn the baseline red without a code change (#33). Bump them here only,
# and only to releases at least 7 days old.

set -uo pipefail

RUFF=0.17.0
SHELLCHECK_PY=0.11.0.1
ZIZMOR=1.30.1
ACTIONLINT_PY=1.7.12.25
PREK=0.5.5

usage() {
  cat <<'EOF'
Usage: scripts/maintenance-baseline.sh
Runs the 8 baseline checks from MAINTENANCE.md with pinned tool versions and
prints one PASS/FAIL line per check plus a summary. Takes no arguments.
Run from the repository root. Needs uv, uvx, git, python3 >= 3.11 and the Bats
submodules (git submodule update --init). The Bats suite runs `prek update`,
which only warns without network access.
Exit codes:
  0  all checks passed
  1  at least one check failed
  2  unknown argument
  3  environment: uv, uvx, git or python3 not on PATH, or the Bats
     submodules not checked out
Examples:
  scripts/maintenance-baseline.sh
  scripts/maintenance-baseline.sh 2>/dev/null | tail -1
EOF
}

case "${1:-}" in
  "") ;;
  -h | --help)
    usage
    exit 0
    ;;
  *)
    echo "Unknown argument: $1 (see --help)" >&2
    exit 2
    ;;
esac

for tool in uv uvx git python3; do
  command -v "$tool" >/dev/null || {
    echo "$tool not on PATH." >&2
    exit 3
  }
done
for bats_lib in bats-core/bin/bats bats-support/load.bash bats-assert/load.bash; do
  [ -e "test/bats/$bats_lib" ] || {
    echo "test/bats/$bats_lib missing: run git submodule update --init" >&2
    exit 3
  }
done

A=plugins/repo-maintenance/assets
passed=0
total=0

check() {
  local name="$1"
  shift
  total=$((total + 1))
  if "$@" >&2; then
    passed=$((passed + 1))
    echo "PASS  $name"
  else
    echo "FAIL  $name"
  fi
}

check "ruff $RUFF" uvx "ruff@$RUFF" check .
check "shellcheck" uvx --from "shellcheck-py==$SHELLCHECK_PY" shellcheck -S warning "$A/maintenance-scan.sh"
check "py_compile" python3 -m py_compile "$A/maintenance-new-deps.py" "$A/maintenance-r-advisories.py" "$A/maintenance-assets.py"
check "zizmor $ZIZMOR" uvx "zizmor@$ZIZMOR" --offline --persona=regular --min-severity=medium "$A"/ci/github-*.yml
check "actionlint" uvx --from "actionlint-py==$ACTIONLINT_PY" actionlint "$A"/ci/github-*.yml
check "manifests are valid JSON" python3 -c "import json; [json.load(open(f)) for f in ['.claude-plugin/marketplace.json', 'plugins/repo-maintenance/.claude-plugin/plugin.json']]"
check "unittest" python3 -m unittest tests/test_python_eol.py tests/test_plugin_manifests.py tests/test_gate_template.py tests/test_r_advisories.py tests/test_assets.py
check "bats" uv run --no-project --with "ruff==$RUFF" --with "prek==$PREK" -- test/bats/bats-core/bin/bats test/

echo "baseline: $passed/$total passed"
[ "$passed" -eq "$total" ]
