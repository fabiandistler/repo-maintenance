# Shared setup for test/*.bats: the vendored bats-support and bats-assert
# libraries (submodules under test/bats/, #73) and the repository root.
# Load it from setup() with `load test_helper`.

bats_require_minimum_version 1.5.0
load bats/bats-support/load
load bats/bats-assert/load

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/.." && pwd)"
# shellcheck disable=SC2034 # used by the test files that load this helper
SETUP_HOOKS="${REPO_ROOT}/plugins/repo-maintenance/skills/prek-hooks/references/setup-hooks.sh"

# new_repo DIR [FILE...] - a Git repo with an author and the given files
# committed, each holding a one-line comment.
new_repo() {
  local dir="$1"
  shift
  mkdir -p "$dir"
  git -C "$dir" init -q
  git -C "$dir" config user.email test@example.com
  git -C "$dir" config user.name test
  local spec
  for spec in "$@"; do
    mkdir -p "$dir/$(dirname "$spec")"
    echo "# ${spec}" >"$dir/$spec"
  done
  if [[ $# -gt 0 ]]; then
    git -C "$dir" add -A
    git -C "$dir" commit -qm init
  fi
}
