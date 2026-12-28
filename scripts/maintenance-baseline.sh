#!/usr/bin/env bash
# maintenance-baseline - the baseline from MAINTENANCE.md, with pinned tool versions.
# Run by maintenance runs before and after a change, and by the `baseline` job in
# .github/workflows/maintenance-gate.yml. Versions are pinned so a tool release
# cannot turn the baseline red without a code change (#33). ruff and shellcheck
# also run as prek hooks, so their versions come from the hook revs in
# .pre-commit-config.yaml (moved by `prek update --cooldown-days 7`); hook and
# baseline cannot disagree. Bump the others here only, and only to releases at
# least 7 days old.

set -uo pipefail

ZIZMOR=1.33.1
ACTIONLINT_PY=1.7.12.25
PREK=0.6.1
# The pytest the unittests run with: tests/test_mutation_python_pytest.py drives the
# Python mutation backend under it (#333). At least 9.0.3, which fixes CVE-2025-71176
# (#465).
PYTEST=9.2.0

usage() {
  cat <<'EOF'
Usage: scripts/maintenance-baseline.sh
Runs the 8 baseline checks from MAINTENANCE.md with pinned tool versions and
prints one PASS/FAIL line per check plus a summary. Takes no arguments.
Run from the repository root. Needs uv, uvx, git, python3 >= 3.11, jq >= 1.7 (the
release on the CI runners) and the Bats submodules (git submodule update --init). The Bats suite runs `prek update`,
which only warns without network access.
Exit codes:
  0  all checks passed
  1  at least one check failed
  2  unknown argument
  3  environment: uv, uvx, git, python3 or jq not on PATH, jq older
     than 1.7, the Bats submodules not checked out, or no ruff or shellcheck-py hook rev
     in .pre-commit-config.yaml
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

for tool in uv uvx git python3 jq; do
  command -v "$tool" >/dev/null || {
    echo "$tool not on PATH." >&2
    exit 3
  }
done
# The tests run jq (workflow run: steps, the stub gh in the Bats suite). jq 1.6
# (RHEL 9) and 1.7 (the ubuntu-latest runners of the `baseline` job) differ in
# edge cases, e.g. `jq -e` on empty input, so a local baseline on 1.6 could
# disagree with CI about the same commit (#214, #216).
JQ_MIN_MAJOR=1
JQ_MIN_MINOR=7
jq_version=$(jq --version 2>/dev/null)
jq_major=0
jq_minor=0
if [[ "$jq_version" =~ ^jq-([0-9]+)\.([0-9]+) ]]; then
  jq_major=$((10#${BASH_REMATCH[1]}))
  jq_minor=$((10#${BASH_REMATCH[2]}))
fi
if ((jq_major < JQ_MIN_MAJOR || (jq_major == JQ_MIN_MAJOR && jq_minor < JQ_MIN_MINOR))); then
  echo "jq ${jq_version:-(no version)} found, jq >= $JQ_MIN_MAJOR.$JQ_MIN_MINOR needed: the CI runners have $JQ_MIN_MAJOR.$JQ_MIN_MINOR, and older releases differ in edge cases." >&2
  exit 3
fi
for bats_lib in bats-core/bin/bats bats-support/load.bash bats-assert/load.bash; do
  [ -e "test/bats/$bats_lib" ] || {
    echo "test/bats/$bats_lib missing: run git submodule update --init" >&2
    exit 3
  }
done

# hook_version REPO_URL - prints the rev of hook repo REPO_URL in
# .pre-commit-config.yaml as a package version: without quotes, the leading v
# and a hook-repo re-tag suffix (shellcheck-py tag v0.11.0.1-1 is PyPI 0.11.0.1).
hook_version() {
  local repo_url="$1" rev
  rev=$(awk -v url="$repo_url" '
    $1 == "-" && $2 == "repo:" { in_repo = ($3 == url); next }
    in_repo && $1 == "rev:" { print $2; exit }
  ' .pre-commit-config.yaml)
  rev=${rev//[\"\']/}
  rev=${rev#v}
  rev=${rev%-[0-9]*}
  [ -n "$rev" ] || {
    echo "No rev for $repo_url in .pre-commit-config.yaml: the baseline takes that tool's version from the hook." >&2
    exit 3
  }
  echo "$rev"
}

RUFF=$(hook_version https://github.com/astral-sh/ruff-pre-commit) || exit 3
SHELLCHECK_PY=$(hook_version https://github.com/shellcheck-py/shellcheck-py) || exit 3

# A uv cooldown in the user's uv.toml (`exclude-newer = "7 days"`) filters exact
# pins too: a pin younger than the cooldown does not resolve and its check fails
# for reasons unrelated to the repository. These pins are chosen on purpose, so
# each pinned package is exempt from the cooldown; its dependencies are not.
COOLDOWN_EXEMPT=(
  --exclude-newer-package "ruff=false"
  --exclude-newer-package "shellcheck-py=false"
  --exclude-newer-package "zizmor=false"
  --exclude-newer-package "actionlint-py=false"
  --exclude-newer-package "prek=false"
  --exclude-newer-package "pytest=false"
)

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

check "ruff $RUFF" uvx "${COOLDOWN_EXEMPT[@]}" "ruff@$RUFF" check .
check "shellcheck" uvx "${COOLDOWN_EXEMPT[@]}" --from "shellcheck-py==$SHELLCHECK_PY" shellcheck -S warning "$A/maintenance-scan.sh"
check "py_compile" python3 -m py_compile "$A/maintenance-new-deps.py" "$A/maintenance-r-advisories.py" "$A/maintenance-assets.py" "$A/maintenance-runs.py" "$A/maintenance-instruction-unicode.py" "$A/maintenance-python-eol.py" "$A/maintenance-mutation-python" "$A/maintenance_mutation_suite.py" "$A/maintenance_mutation_hook.py" "$A"/maintenance_assets/*.py
# The shipped gates and this repo's own workflow and Dependabot config (#110):
# the gate below has no workflow-security job, so this is the only zizmor run
# over the pins Dependabot moves.
check "zizmor $ZIZMOR" uvx "${COOLDOWN_EXEMPT[@]}" "zizmor@$ZIZMOR" --offline --persona=regular --min-severity=medium "$A"/ci/github-*.yml .github/workflows/ .github/dependabot.yml
check "actionlint" uvx "${COOLDOWN_EXEMPT[@]}" --from "actionlint-py==$ACTIONLINT_PY" actionlint "$A"/ci/github-*.yml .github/workflows/*.yml
check "manifests are valid JSON" python3 -c "import json; [json.load(open(f)) for f in ['.claude-plugin/marketplace.json', 'plugins/repo-maintenance/.claude-plugin/plugin.json']]"
# MAINTENANCE_BASELINE_PYTEST tells tests/test_mutation_python_pytest.py that this run
# provides pytest, so it fails without it; other runs of the suite skip it.
MAINTENANCE_BASELINE_PYTEST="$PYTEST" check "unittest" uv run --no-project "${COOLDOWN_EXEMPT[@]}" --python python3 --with "pytest==$PYTEST" -- python3 -m unittest tests/test_python_eol.py tests/test_plugin_manifests.py tests/test_gate_*.py tests/test_r_advisories.py tests/test_new_deps.py tests/test_instruction_unicode.py tests/test_review_workflow.py tests/test_report_auto_merge.py tests/test_self_merge_paths.py tests/test_factory_*.py tests/test_assets_*.py tests/test_mutation_python*.py tests/test_runs_*.py tests/test_scan_*.py tests/test_docs_*.py tests/test_eval_*.py tests/test_prek_hooks_pins.py
check "bats" uv run --no-project "${COOLDOWN_EXEMPT[@]}" --with "ruff==$RUFF" --with "prek==$PREK" -- test/bats/bats-core/bin/bats test/

echo "baseline: $passed/$total passed"
[ "$passed" -eq "$total" ]
