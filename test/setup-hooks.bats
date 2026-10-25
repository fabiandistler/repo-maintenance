#!/usr/bin/env bats
# Acceptance test for the prek-hooks skill (#22): bootstraps hooks in temp R,
# Python and shell repos with setup-hooks.sh and checks the generated config
# and the installed hook types. Needs git, prek and network access for
# `prek update` (offline, revs stay at the fragment pins and a warning prints).

setup() {
  load test_helper
  command -v prek >/dev/null ||
    fail "prek not on PATH; scripts/maintenance-baseline.sh runs this with the pinned version"
  PLUGIN="${REPO_ROOT}/plugins/repo-maintenance"
}

# The gitleaks rev must come from `prek update` or the fragment pin, so it has
# to be a tag, not empty.
assert_gitleaks_rev() {
  grep -A1 'repo: https://github.com/gitleaks/gitleaks' "$1" | grep -Eq 'rev: v[0-9]+\.'
}

@test "no static pre-commit config shipped under plugins/" {
  run find "$PLUGIN" -name 'pre-commit-config.yaml'
  assert_output ""
}

@test "setup script is executable" {
  [ -x "$SETUP_HOOKS" ]
}

# A formatter that runs in CI is warned about (workflow, Makefile, R
# DESCRIPTION Suggests) without changing the exit code (#46). --no-install is
# enough: the warning prints before any installation.
@test "CI formatter in a workflow: WARNING names the file, exit 0" {
  new_repo "${BATS_TEST_TMPDIR}/repo" DESCRIPTION R/hello.R .github/workflows/style.yaml
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'on: push\njobs:\n  style:\n    steps:\n      - run: styler::style_pkg()\n' \
    >.github/workflows/style.yaml
  run --separate-stderr "$SETUP_HOOKS" --no-install
  assert_success
  assert_stderr --partial "WARNING: .github/workflows/style.yaml"
}

@test "CI formatter in a Makefile: WARNING names the file" {
  new_repo "${BATS_TEST_TMPDIR}/repo" Makefile pyproject.toml
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'style:\n\tblack .\n' >Makefile
  run --separate-stderr "$SETUP_HOOKS" --no-install
  assert_stderr --partial "WARNING: Makefile"
}

@test "CI formatter in DESCRIPTION Suggests: WARNING names the file" {
  new_repo "${BATS_TEST_TMPDIR}/repo" DESCRIPTION
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: probe\nTitle: A blackbox helper\nSuggests:\n    styler,\n    testthat\n' >DESCRIPTION
  run --separate-stderr "$SETUP_HOOKS" --no-install
  assert_stderr --partial "WARNING: DESCRIPTION"
}

# A formatter word outside the Suggests block (free text, e.g. the Title or
# Description field) must not trigger the warning.
@test "formatter word outside DESCRIPTION Suggests: no formatter WARNING" {
  new_repo "${BATS_TEST_TMPDIR}/repo" DESCRIPTION
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: probe\nDescription: Formats like black, but only in words.\n' >DESCRIPTION
  run --separate-stderr "$SETUP_HOOKS" --no-install
  refute_stderr --partial formatter
}

@test "no CI formatter: no formatter WARNING" {
  new_repo "${BATS_TEST_TMPDIR}/repo" pyproject.toml
  cd "${BATS_TEST_TMPDIR}/repo"
  run --separate-stderr "$SETUP_HOOKS" --no-install
  refute_stderr --partial formatter
}

@test "R repo: builtin base, lintr on pre-push, default .lintr, .Rbuildignore, exclude" {
  new_repo "${BATS_TEST_TMPDIR}/repo" DESCRIPTION R/hello.R
  cd "${BATS_TEST_TMPDIR}/repo"
  run --separate-stderr "$SETUP_HOOKS"
  assert_success
  # The Written line reports the lintr config state (#49).
  assert_output --partial 'lintr-config=default'
  assert_gitleaks_rev .pre-commit-config.yaml
  grep -q 'id: lintr' .pre-commit-config.yaml
  grep -q 'repo: builtin' .pre-commit-config.yaml
  run ! grep -q 'pre-commit/pre-commit-hooks' .pre-commit-config.yaml
  [ -f .git/hooks/pre-commit ]
  [ -f .git/hooks/pre-push ]
  grep -q 'linters: linters_with_defaults(' .lintr
  grep -q 'object_usage_linter()' .lintr
  grep -q 'unused_import_linter()' .lintr
  grep -qF 'brace_linter = NULL' .lintr
  run ! grep -q 'exclusions' .lintr
  # Files the script itself creates must not become an R CMD check NOTE (#45).
  grep -qF '^\.pre-commit-config\.yaml$' .Rbuildignore
  grep -qF '^\.lintr$' .Rbuildignore
  grep -qxF "exclude: '^(R/RcppExports\.R|R/cpp11\.R|doc/|docs/)'" .pre-commit-config.yaml
}

@test "R repo: an existing config is never overwritten (exit 4); --force reruns idempotently" {
  new_repo "${BATS_TEST_TMPDIR}/repo" DESCRIPTION R/hello.R
  cd "${BATS_TEST_TMPDIR}/repo"
  run "$SETUP_HOOKS" --no-install
  assert_success
  run "$SETUP_HOOKS" --no-install
  assert_failure 4
  # A --force rerun runs the .Rbuildignore append again (#45): the entries
  # must stay single instead of piling up per run.
  run "$SETUP_HOOKS" --force --no-install
  assert_success
  run grep -cF '^\.pre-commit-config\.yaml$' .Rbuildignore
  assert_output 1
}

@test "Python repo: compat base, ruff, pre-commit hook only, no R additions" {
  new_repo "${BATS_TEST_TMPDIR}/repo" pyproject.toml src/pkg/__init__.py
  cd "${BATS_TEST_TMPDIR}/repo"
  run "$SETUP_HOOKS"
  assert_success
  assert_gitleaks_rev .pre-commit-config.yaml
  grep -q 'id: ruff-check' .pre-commit-config.yaml
  grep -q 'pre-commit/pre-commit-hooks' .pre-commit-config.yaml
  run ! grep -q 'repo: builtin' .pre-commit-config.yaml
  [ -f .git/hooks/pre-commit ]
  [ ! -e .git/hooks/pre-push ]
  # Python-only repos guard the R additions against shooting outside their side (#45).
  [ ! -e .Rbuildignore ]
  run ! grep -q '^exclude:' .pre-commit-config.yaml
}

# The maintenance-run bootstrap writes the config without installing hooks,
# so the bootstrap commit itself does not run them.
@test "--no-install: config written with gitleaks, no hook installed, base reported" {
  new_repo "${BATS_TEST_TMPDIR}/repo" pyproject.toml
  cd "${BATS_TEST_TMPDIR}/repo"
  run --separate-stderr "$SETUP_HOOKS" --no-install
  assert_success
  assert_gitleaks_rev .pre-commit-config.yaml
  [ ! -e .git/hooks/pre-commit ]
  assert_output --partial 'base=base-compat.yaml (auto-selected: not pure R)'
}

# The base auto-selection is the script's decision; --builtin and --compat
# force a base in a repo of any type (#47). An existing .lintr is the repo's
# own lint scope; setup must leave it byte-identical, with no second linters
# key appended (#49).
@test "--compat in an R repo: compat base, R hooks, existing .lintr kept" {
  new_repo "${BATS_TEST_TMPDIR}/repo" DESCRIPTION
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'linters: linters_with_defaults(any_is_na_linter())\n' >"${BATS_TEST_TMPDIR}/lintr-ref.dcf"
  cp "${BATS_TEST_TMPDIR}/lintr-ref.dcf" .lintr
  run --separate-stderr "$SETUP_HOOKS" --compat --no-install
  assert_success
  assert_output --partial 'lintr-config=existing'
  grep -q 'pre-commit/pre-commit-hooks' .pre-commit-config.yaml
  run ! grep -q 'repo: builtin' .pre-commit-config.yaml
  grep -q 'id: lintr' .pre-commit-config.yaml
  cmp "${BATS_TEST_TMPDIR}/lintr-ref.dcf" .lintr
  run grep -c '^linters:' .lintr
  assert_output 1
  # An existing .lintr is "found" rather than written: the entry is still added (#45).
  grep -qF '^\.pre-commit-config\.yaml$' .Rbuildignore
  grep -qF '^\.lintr$' .Rbuildignore
}

@test "--builtin in a Python repo: builtin base used" {
  new_repo "${BATS_TEST_TMPDIR}/repo" pyproject.toml
  cd "${BATS_TEST_TMPDIR}/repo"
  run "$SETUP_HOOKS" --builtin --no-install
  assert_success
  grep -q 'repo: builtin' .pre-commit-config.yaml
}

@test "--builtin together with --compat: refused with exit 2, no config written" {
  new_repo "${BATS_TEST_TMPDIR}/repo" pyproject.toml
  cd "${BATS_TEST_TMPDIR}/repo"
  run "$SETUP_HOOKS" --builtin --compat --no-install
  assert_failure 2
  [ ! -e .pre-commit-config.yaml ]
}
