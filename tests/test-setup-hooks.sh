#!/usr/bin/env bash
# Acceptance test for the prek-hooks skill (issue #22): bootstraps hooks in a
# temp R repo and a temp Python repo and checks the generated config and the
# installed hook types. Needs git, prek and network access (prek update).

set -euo pipefail

usage() {
  cat <<'EOF'
Usage: tests/test-setup-hooks.sh
Bootstraps prek hooks in temp R and Python repos with the prek-hooks setup
script and checks the generated config and installed hooks.
Needs git, prek and network access (prek update). Takes no arguments.
Exit codes:
  0  all checks passed
  1  at least one check failed
  2  unknown argument
  3  environment: git or prek not on PATH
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

for tool in git prek; do
  command -v "$tool" >/dev/null 2>&1 || {
    echo "$tool not on PATH." >&2
    exit 3
  }
done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN="${REPO_ROOT}/plugins/repo-maintenance"
SETUP="${PLUGIN}/skills/prek-hooks/references/setup-hooks.sh"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
failures=0

check() {
  local label="$1"
  shift
  if "$@"; then
    echo "ok   - $label"
  else
    echo "FAIL - $label" >&2
    failures=$((failures + 1))
  fi
}

new_repo() {
  local dir="$1"
  shift
  mkdir -p "$dir"
  git -C "$dir" init -q
  git -C "$dir" config user.email test@example.com
  git -C "$dir" config user.name test
  for spec in "$@"; do
    mkdir -p "$dir/$(dirname "$spec")"
    echo "# ${spec}" >"$dir/$spec"
  done
  git -C "$dir" add -A
  git -C "$dir" commit -qm init
}

# The gitleaks rev must come from `prek update`, so it has to be a tag, not empty.
has_gitleaks_rev() {
  grep -A1 'repo: https://github.com/gitleaks/gitleaks' "$1" | grep -Eq 'rev: v[0-9]+\.'
}

check "no static pre-commit config shipped under plugins/" \
  bash -c "! find '$PLUGIN' -name 'pre-commit-config.yaml' | grep -q ."
check "setup script is executable" test -x "$SETUP"

# A formatter that runs in CI is warned about (workflow, Makefile, R
# DESCRIPTION Suggests) without changing the exit code (issue #46).
# --no-install is enough: the warning prints before any installation.
CI_WORKFLOW_REPO="${WORK}/ci-workflow-repo"
new_repo "$CI_WORKFLOW_REPO" DESCRIPTION R/hello.R .github/workflows/style.yaml
mkdir -p "$CI_WORKFLOW_REPO/.github/workflows"
printf 'on: push\njobs:\n  style:\n    steps:\n      - run: styler::style_pkg()\n' \
  >"$CI_WORKFLOW_REPO/.github/workflows/style.yaml"
set +e
CI_WORKFLOW_ERR="$(cd "$CI_WORKFLOW_REPO" && "$SETUP" --no-install 2>&1 >/dev/null)"
ci_workflow_status=$?
set -e
check "CI formatter workflow: setup exits 0" test "$ci_workflow_status" -eq 0
check "CI formatter workflow: WARNING names the file" \
  grep -q 'WARNING: .github/workflows/style.yaml' <<<"$CI_WORKFLOW_ERR"

CI_MAKEFILE_REPO="${WORK}/ci-makefile-repo"
new_repo "$CI_MAKEFILE_REPO" Makefile pyproject.toml
printf 'style:\n\tblack .\n' >"$CI_MAKEFILE_REPO/Makefile"
set +e
CI_MAKEFILE_ERR="$(cd "$CI_MAKEFILE_REPO" && "$SETUP" --no-install 2>&1 >/dev/null)"
set -e
check "CI formatter Makefile: WARNING names the file" \
  grep -q 'WARNING: Makefile' <<<"$CI_MAKEFILE_ERR"

CI_DESCRIPTION_REPO="${WORK}/ci-description-repo"
new_repo "$CI_DESCRIPTION_REPO" DESCRIPTION
printf 'Package: probe\nTitle: A blackbox helper\nSuggests:\n    styler,\n    testthat\n' \
  >"$CI_DESCRIPTION_REPO/DESCRIPTION"
set +e
CI_DESCRIPTION_ERR="$(cd "$CI_DESCRIPTION_REPO" && "$SETUP" --no-install 2>&1 >/dev/null)"
set -e
check "CI formatter DESCRIPTION Suggests: WARNING names the file" \
  grep -q 'WARNING: DESCRIPTION' <<<"$CI_DESCRIPTION_ERR"

# A formatter word outside the Suggests block (free text, e.g. the Title or
# Description field) must not trigger the warning.
CI_FREE_TEXT_REPO="${WORK}/ci-free-text-repo"
new_repo "$CI_FREE_TEXT_REPO" DESCRIPTION
printf 'Package: probe\nDescription: Formats like black, but only in words.\n' \
  >"$CI_FREE_TEXT_REPO/DESCRIPTION"
set +e
CI_FREE_TEXT_ERR="$(cd "$CI_FREE_TEXT_REPO" && "$SETUP" --no-install 2>&1 >/dev/null)"
set -e
check "formatter word outside Suggests: no WARNING" \
  bash -c "! grep -q formatter" <<<"$CI_FREE_TEXT_ERR"

CI_NONE_REPO="${WORK}/ci-none-repo"
new_repo "$CI_NONE_REPO" pyproject.toml
set +e
CI_NONE_ERR="$(cd "$CI_NONE_REPO" && "$SETUP" --no-install 2>&1 >/dev/null)"
set -e
check "no CI formatter: no formatter WARNING" \
  bash -c "! grep -q formatter" <<<"$CI_NONE_ERR"

R_REPO="${WORK}/r-repo"
new_repo "$R_REPO" DESCRIPTION R/hello.R
# stdout is captured: the Written line reports the lintr config state (#49).
set +e
R_OUT="$(cd "$R_REPO" && "$SETUP" 2>/dev/null)"
r_setup_status=$?
set -e
check "R repo: setup exits 0" test "$r_setup_status" -eq 0
check "R repo: Written line names the lintr config state" \
  grep -q 'lintr-config=default' <<<"$R_OUT"
check "R repo: config includes gitleaks with a real rev" has_gitleaks_rev "$R_REPO/.pre-commit-config.yaml"
check "R repo: config includes lintr" grep -q 'id: lintr' "$R_REPO/.pre-commit-config.yaml"
check "R repo: builtin base auto-selected (pure R)" grep -q 'repo: builtin' "$R_REPO/.pre-commit-config.yaml"
check "R repo: compat base not used for pure R" bash -c "! grep -q 'pre-commit/pre-commit-hooks' '$R_REPO/.pre-commit-config.yaml'"
check "R repo: pre-commit hook installed" test -f "$R_REPO/.git/hooks/pre-commit"
check "R repo: pre-push hook installed" test -f "$R_REPO/.git/hooks/pre-push"
check "R repo: default .lintr written" grep -q 'linters: linters_with_defaults(' "$R_REPO/.lintr"
check "R repo: default .lintr lints object_usage" grep -q 'object_usage_linter()' "$R_REPO/.lintr"
check "R repo: default .lintr lints unused_import" grep -q 'unused_import_linter()' "$R_REPO/.lintr"
check "R repo: default .lintr disables brace_linter for air" grep -qF 'brace_linter = NULL' "$R_REPO/.lintr"
check "R repo: default .lintr ships no exclusions" \
  bash -c "! grep -q 'exclusions' '$R_REPO/.lintr'"
# Files the script itself creates must not become an R CMD check NOTE (#45).
check "R repo: .Rbuildignore created when the repo had none" test -f "$R_REPO/.Rbuildignore"
check "R repo: .Rbuildignore ignores the pre-commit config" \
  grep -qF '^\.pre-commit-config\.yaml$' "$R_REPO/.Rbuildignore"
check "R repo: .Rbuildignore ignores the default .lintr" \
  grep -qF '^\.lintr$' "$R_REPO/.Rbuildignore"
check "R repo: top-level exclude skips generated R files" \
  grep -qxF "exclude: '^(R/RcppExports\.R|R/cpp11\.R|doc/|docs/)'" "$R_REPO/.pre-commit-config.yaml"
set +e
(cd "$R_REPO" && "$SETUP" >/dev/null 2>&1)
rerun_status=$?
set -e
check "R repo: existing config is never overwritten (exit 4)" test "$rerun_status" -eq 4
# A --force rerun runs the .Rbuildignore append again (issue #45): the entries
# must stay single instead of piling up per run.
set +e
(cd "$R_REPO" && "$SETUP" --force --no-install >/dev/null 2>&1)
force_rerun_status=$?
set -e
check "R repo: --force rerun exits 0" test "$force_rerun_status" -eq 0
check "R repo: .Rbuildignore entry not duplicated on rerun" \
  bash -c "test \"\$(grep -cF '^\.pre-commit-config\.yaml$' '$R_REPO/.Rbuildignore')\" = 1"

PY_REPO="${WORK}/py-repo"
new_repo "$PY_REPO" pyproject.toml src/pkg/__init__.py
check "Python repo: setup exits 0" bash -c "cd '$PY_REPO' && '$SETUP' >/dev/null"
check "Python repo: config includes gitleaks with a real rev" has_gitleaks_rev "$PY_REPO/.pre-commit-config.yaml"
check "Python repo: config includes ruff" grep -q 'id: ruff-check' "$PY_REPO/.pre-commit-config.yaml"
check "Python repo: compat base auto-selected" grep -q 'pre-commit/pre-commit-hooks' "$PY_REPO/.pre-commit-config.yaml"
check "Python repo: builtin base not auto-selected" bash -c "! grep -q 'repo: builtin' '$PY_REPO/.pre-commit-config.yaml'"
check "Python repo: pre-commit hook installed" test -f "$PY_REPO/.git/hooks/pre-commit"
check "Python repo: no pre-push hook" test ! -e "$PY_REPO/.git/hooks/pre-push"
# Python-only repos guard the R additions against shooting outside their side (#45).
check "Python repo: no .Rbuildignore created" test ! -e "$PY_REPO/.Rbuildignore"
check "Python repo: no top-level exclude key" \
  bash -c "! grep -q '^exclude:' '$PY_REPO/.pre-commit-config.yaml'"

# The maintenance-run bootstrap writes the config without installing hooks,
# so the bootstrap commit itself does not run them.
BOOT_REPO="${WORK}/bootstrap-repo"
new_repo "$BOOT_REPO" pyproject.toml
set +e
BOOT_OUT="$(cd "$BOOT_REPO" && "$SETUP" --no-install 2>/dev/null)"
boot_status=$?
set -e
check "--no-install: setup exits 0" test "$boot_status" -eq 0
check "--no-install: config includes gitleaks" has_gitleaks_rev "$BOOT_REPO/.pre-commit-config.yaml"
check "--no-install: no pre-commit hook installed" test ! -e "$BOOT_REPO/.git/hooks/pre-commit"
check "--no-install: Written line reports the auto-selected base" \
  grep -q 'base=base-compat.yaml (auto-selected: not pure R)' <<<"$BOOT_OUT"

# The base auto-selection is the script's decision; --builtin and --compat
# force a base in a repo of any type (issue #47). --no-install is enough to
# test the written config.
# An existing .lintr is the repo's own lint scope; setup must leave it
# byte-identical, with no second linters key appended (#49).
COMPAT_LINTR_REF="${WORK}/lintr-ref.dcf"
COMPAT_R_REPO="${WORK}/compat-r-repo"
new_repo "$COMPAT_R_REPO" DESCRIPTION
printf 'linters: linters_with_defaults(any_is_na_linter())\n' >"$COMPAT_LINTR_REF"
cp "$COMPAT_LINTR_REF" "$COMPAT_R_REPO/.lintr"
set +e
COMPAT_OUT="$(cd "$COMPAT_R_REPO" && "$SETUP" --compat --no-install 2>/dev/null)"
compat_status=$?
set -e
check "--compat in R repo: setup exits 0" test "$compat_status" -eq 0
check "--compat in R repo: Written line names the lintr config state" \
  grep -q 'lintr-config=existing' <<<"$COMPAT_OUT"
check "--compat in R repo: compat base used" grep -q 'pre-commit/pre-commit-hooks' "$COMPAT_R_REPO/.pre-commit-config.yaml"
check "--compat in R repo: builtin base not used" bash -c "! grep -q 'repo: builtin' '$COMPAT_R_REPO/.pre-commit-config.yaml'"
check "--compat in R repo: R hooks still included" grep -q 'id: lintr' "$COMPAT_R_REPO/.pre-commit-config.yaml"
check "--compat in R repo: existing .lintr byte-identical" cmp -s "$COMPAT_LINTR_REF" "$COMPAT_R_REPO/.lintr"
check "--compat in R repo: no second linters key appended" \
  bash -c "test \"\$(grep -c '^linters:' '$COMPAT_R_REPO/.lintr')\" = 1"
# An existing .lintr is "found" rather than written: the entry is still added (#45).
check "--compat in R repo: .Rbuildignore ignores the pre-commit config" \
  grep -qF '^\.pre-commit-config\.yaml$' "$COMPAT_R_REPO/.Rbuildignore"
check "--compat in R repo: .Rbuildignore ignores the pre-existing .lintr" \
  grep -qF '^\.lintr$' "$COMPAT_R_REPO/.Rbuildignore"

FORCED_BUILTIN_REPO="${WORK}/forced-builtin-repo"
new_repo "$FORCED_BUILTIN_REPO" pyproject.toml
set +e
(cd "$FORCED_BUILTIN_REPO" && "$SETUP" --builtin --no-install >/dev/null 2>&1)
forced_builtin_status=$?
set -e
check "--builtin in Python repo: setup exits 0" test "$forced_builtin_status" -eq 0
check "--builtin in Python repo: builtin base used" grep -q 'repo: builtin' "$FORCED_BUILTIN_REPO/.pre-commit-config.yaml"

BOTH_FLAGS_REPO="${WORK}/both-flags-repo"
new_repo "$BOTH_FLAGS_REPO" pyproject.toml
set +e
(cd "$BOTH_FLAGS_REPO" && "$SETUP" --builtin --compat --no-install >/dev/null 2>&1)
both_flags_status=$?
set -e
check "--builtin together with --compat: refused with exit 2" test "$both_flags_status" -eq 2
check "--builtin together with --compat: no config written" test ! -e "$BOTH_FLAGS_REPO/.pre-commit-config.yaml"

if [[ $failures -gt 0 ]]; then
  echo "${failures} check(s) failed." >&2
  exit 1
fi
echo "All checks passed."
