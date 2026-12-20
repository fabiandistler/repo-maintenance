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

# Whether git runs a hook for event $1. prek before 0.6, or with a git
# without config-based hooks, writes a shim to .git/hooks/<event>; prek 0.6 on
# git >= 2.54 registers it as hook.<name>.event in .git/config instead (#437).
# `git hook list` sees both forms; older git lacks it and has only the shim.
# The global and system config are cut off so only the repo's own
# registration counts, not a hook.<name>.event on the test machine.
hook_installed() {
  [ -f ".git/hooks/$1" ] ||
    GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 git hook list "$1" >/dev/null 2>&1
}

@test "no static pre-commit config shipped under plugins/" {
  run find "$PLUGIN" -name 'pre-commit-config.yaml'
  assert_output ""
}

@test "setup script is executable" {
  [ -x "$SETUP_HOOKS" ]
}

@test "--help points to the plugin-wide exit code table (#96)" {
  run --separate-stderr "$SETUP_HOOKS" --help
  assert_success
  assert_output --partial 'Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md'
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
  hook_installed pre-commit
  hook_installed pre-push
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
  hook_installed pre-commit
  run ! hook_installed pre-push
  # Python-only repos guard the R additions against shooting outside their side (#45).
  [ ! -e .Rbuildignore ]
  run ! grep -q '^exclude:' .pre-commit-config.yaml
  # ... and the shell additions (#73).
  run ! grep -q 'id: bats' .pre-commit-config.yaml
  [ ! -e .gitmodules ]
}

# The maintenance-run bootstrap writes the config without installing hooks,
# so the bootstrap commit itself does not run them.
@test "--no-install: config written with gitleaks, no hook installed, base reported" {
  new_repo "${BATS_TEST_TMPDIR}/repo" pyproject.toml
  cd "${BATS_TEST_TMPDIR}/repo"
  run --separate-stderr "$SETUP_HOOKS" --no-install
  assert_success
  assert_gitleaks_rev .pre-commit-config.yaml
  assert_output --partial 'base=base-compat.yaml (auto-selected: not pure R)'
  run ! hook_installed pre-commit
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

# bats_pins - the `<name> <tag> <commit>` lines of the Bats fragment.
bats_pins() {
  sed -n 's/^  # bats-submodule: //p' "${PLUGIN}/skills/prek-hooks/references/fragments/bats.yaml"
}

# Offline clones of the Bats submodules: rewrite the upstream URL to this
# repo's vendored checkouts, which sit at the same commits (next test).
use_vendored_bats_remotes() {
  export GIT_CONFIG_COUNT=2
  export GIT_CONFIG_KEY_0="url.${REPO_ROOT}/test/bats/.insteadOf"
  export GIT_CONFIG_VALUE_0="https://github.com/bats-core/"
  export GIT_CONFIG_KEY_1="protocol.file.allow"
  export GIT_CONFIG_VALUE_1="always"
}

@test "the Bats fragment pins the commits this repo vendors under test/bats/" {
  run bats_pins
  assert_success
  [ "${#lines[@]}" -eq 3 ]
  local name commit
  while read -r name _ commit; do
    run git -C "$REPO_ROOT" ls-files -s -- "test/bats/${name}"
    assert_output --regexp "^160000 ${commit} 0"$'\t'"test/bats/${name}$"
  done < <(bats_pins)
}

# commit_script REPO PATH [LINE...] - commits an executable Bash script whose
# case statement answers --help with exit 0; extra lines go before the case.
commit_script() {
  local repo="$1" path="$2"
  shift 2
  mkdir -p "$repo/$(dirname "$path")"
  {
    printf '#!/usr/bin/env bash\n'
    printf '%s\n' "$@"
    printf 'case "${1:-}" in\n  -h | --help) echo "Usage: tool"; exit 0 ;;\nesac\n'
  } >"$repo/$path"
  chmod +x "$repo/$path"
  git -C "$repo" add -- "$path"
  git -C "$repo" commit -qm "add $path"
}

@test "shell repo: Bats submodules at the pins, bats on pre-push, hook runs the suite" {
  use_vendored_bats_remotes
  new_repo "${BATS_TEST_TMPDIR}/repo" README.md
  commit_script "${BATS_TEST_TMPDIR}/repo" bin/tool.sh
  cd "${BATS_TEST_TMPDIR}/repo"
  run --separate-stderr "$SETUP_HOOKS"
  assert_success
  assert_output --partial 'Added Bats submodule test/bats/bats-core at v1.14.0'
  assert_output --partial 'Wrote test/smoke.bats: --help smoke test for bin/tool.sh'
  grep -q 'id: shellcheck' .pre-commit-config.yaml
  grep -qF 'args: [-S, info, -i, SC2086]' .pre-commit-config.yaml
  grep -q 'id: curl-needs-fail' .pre-commit-config.yaml
  grep -A10 'id: bats$' .pre-commit-config.yaml | grep -qF 'stages: [pre-push]'
  hook_installed pre-commit
  hook_installed pre-push
  local name commit
  while read -r name _ commit; do
    run git config -f .gitmodules "submodule.test/bats/${name}.url"
    assert_output "https://github.com/bats-core/${name}"
    run git ls-files -s -- "test/bats/${name}"
    assert_output --partial "160000 ${commit} 0"
  done < <(bats_pins)

  # A repo without tests gets a staged --help smoke test for its executable
  # script, and the installed hook runs it green over test/*.bats only.
  run git diff --cached --name-only -- test/smoke.bats
  assert_output test/smoke.bats
  run prek run bats --hook-stage pre-push --verbose
  assert_success
  assert_output --partial 'ok 1 bin/tool.sh --help exits 0'

  # A rerun keeps the existing submodules and the first test.
  cp test/smoke.bats "${BATS_TEST_TMPDIR}/smoke-first-run.bats"
  run --separate-stderr "$SETUP_HOOKS" --force --no-install
  assert_success
  assert_output --partial 'Kept existing test/bats/bats-core'
  assert_output --partial 'Kept existing Bats tests in test/'
  assert_output --partial 'plus --hook-type pre-commit --hook-type pre-push in R and shell repos'
  cmp test/smoke.bats "${BATS_TEST_TMPDIR}/smoke-first-run.bats"
}

@test "shell repo without a --help script: skipped placeholder naming the rule, hook green" {
  use_vendored_bats_remotes
  # Not executable, and executable but exempt: neither may get a smoke test.
  new_repo "${BATS_TEST_TMPDIR}/repo" lib/sourced.sh
  commit_script "${BATS_TEST_TMPDIR}/repo" hooks/post-merge.sh '# bats-exempt: git hook'
  cd "${BATS_TEST_TMPDIR}/repo"
  run --separate-stderr "$SETUP_HOOKS"
  assert_success
  assert_output --partial 'Wrote test/smoke.bats: placeholder, replace it with real tests'
  grep -q 'TODO: committed, executable shell scripts need Bats tests' test/smoke.bats
  run ! grep -q 'post-merge' test/smoke.bats
  run prek run bats --hook-stage pre-push --verbose
  assert_success
  assert_output --partial '# skip'
}

@test "shell repo with Bats tests: existing tests untouched, no first test written" {
  use_vendored_bats_remotes
  new_repo "${BATS_TEST_TMPDIR}/repo" test/own.bats
  commit_script "${BATS_TEST_TMPDIR}/repo" bin/tool.sh
  cd "${BATS_TEST_TMPDIR}/repo"
  cp test/own.bats "${BATS_TEST_TMPDIR}/own.bats"
  run --separate-stderr "$SETUP_HOOKS" --no-install
  assert_success
  assert_output --partial 'Kept existing Bats tests in test/'
  cmp test/own.bats "${BATS_TEST_TMPDIR}/own.bats"
  [ ! -e test/smoke.bats ]
}

@test "shell repo: the bats hook names the init command when submodules are missing" {
  use_vendored_bats_remotes
  new_repo "${BATS_TEST_TMPDIR}/repo" bin/tool.sh
  cd "${BATS_TEST_TMPDIR}/repo"
  run "$SETUP_HOOKS" --no-install
  assert_success
  git add -A
  git commit -qm "hooks and Bats submodules"
  git clone -q "${BATS_TEST_TMPDIR}/repo" "${BATS_TEST_TMPDIR}/clone"
  cd "${BATS_TEST_TMPDIR}/clone"
  run prek run bats --hook-stage pre-push
  assert_failure
  assert_output --partial 'test/bats/bats-core/bin/bats missing: run git submodule update --init'
}

@test "shell repo: an unreachable Bats remote exits 3 naming the submodule" {
  export GIT_CONFIG_COUNT=1
  export GIT_CONFIG_KEY_0="url.${BATS_TEST_TMPDIR}/nowhere/.insteadOf"
  export GIT_CONFIG_VALUE_0="https://github.com/bats-core/"
  new_repo "${BATS_TEST_TMPDIR}/repo" bin/tool.sh
  cd "${BATS_TEST_TMPDIR}/repo"
  run --separate-stderr "$SETUP_HOOKS" --no-install
  assert_failure 3
  assert_stderr --partial 'Could not add Bats submodule test/bats/bats-core at v1.14.0.'
  [ ! -e .pre-commit-config.yaml ]
}

# Shebang and executable bit (#93): both bases carry the two pre-commit-hooks
# checks, which read the mode from the git index under core.fileMode=false,
# where ruff's EXE rules are skipped on WSL. The token hook copy is staged
# executable even there, so a fresh setup passes its own check.
@test "both bases check shebang against the executable bit, from the index (#93)" {
  local base
  for base in --compat --builtin; do
    rm -rf "${BATS_TEST_TMPDIR}/repo"
    new_repo "${BATS_TEST_TMPDIR}/repo" pyproject.toml
    cd "${BATS_TEST_TMPDIR}/repo"
    git config core.fileMode false
    run "$SETUP_HOOKS" "$base" --no-install
    assert_success
    grep -q 'id: check-shebang-scripts-are-executable' .pre-commit-config.yaml || fail "$base: no shebang hook"
    grep -q 'id: check-executables-have-shebangs' .pre-commit-config.yaml || fail "$base: no executable hook"
    grep -qF "exclude: '\.bats\$'" .pre-commit-config.yaml || fail "$base: .bats not excluded"
    run git ls-files -s scripts/hooks/check-file-tokens.sh
    assert_output --partial '100755 '
  done
}

@test "the builtin base fails a shebang script staged at 100644, on any filesystem (#93)" {
  new_repo "${BATS_TEST_TMPDIR}/repo" pyproject.toml
  cd "${BATS_TEST_TMPDIR}/repo"
  git config core.fileMode false
  run "$SETUP_HOOKS" --builtin --no-install
  assert_success
  run prek run check-shebang-scripts-are-executable check-executables-have-shebangs --all-files
  assert_success
  printf '#!/usr/bin/env python3\nprint(1)\n' >tool.py
  chmod 755 tool.py
  git add tool.py
  git update-index --chmod=-x tool.py
  run prek run check-shebang-scripts-are-executable --all-files
  assert_failure
  assert_output --partial 'tool.py has a shebang but is not marked executable'
}
