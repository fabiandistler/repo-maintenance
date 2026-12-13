#!/usr/bin/env bats
# maintenance-scan.sh (#52): the --help text, the exit codes 0 (scan ran),
# 2 (usage error), 3 (environment error) and 6 (a check blocked, #83, #96), and the
# dead-exports and test-flakiness jobs against temp Git repos. Needs git only:
# test-flakiness is a pure grep; dead-exports runs with Rscript stubbed or absent (blocked)
# and its Python __all__ check for real (python3), or with python3 absent (blocked).
# deps-audit is in maintenance-scan-deps-audit.bats and maintenance-scan-dependabot.bats.
# In a repo with no DESCRIPTION, pyproject.toml or requirements.txt only dead-exports
# exits 3; test-flakiness and deps-audit's Renovate/Dependabot check still run.

setup() {
  load test_helper
  load scan_helper
}

@test "scan script is executable" {
  [ -x "$SCAN" ]
}

@test "--help prints the usage with the three jobs, exit 0, silent stderr" {
  cd "$NOREPO"
  run --separate-stderr "$SCAN" --help
  assert_success
  assert_output --partial "Usage: scripts/maintenance-scan.sh"
  assert_output --partial "test-flakiness"
  assert_stderr ""
}

@test "--help documents exit 6 for a blocked check and points to the plugin-wide table" {
  cd "$NOREPO"
  run --separate-stderr "$SCAN" --help
  assert_success
  assert_output --partial "6  blocked: a required tool is missing or a data source is unreachable"
  assert_output --partial 'Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md'
}

@test "unknown job exits 2 and points to --help" {
  cd "$NOREPO"
  run --separate-stderr "$SCAN" security
  assert_failure 2
  assert_stderr --partial "Unknown job: security (see --help)"
}

@test "missing job exits 2 and points to --help" {
  cd "$NOREPO"
  run --separate-stderr "$SCAN"
  assert_failure 2
  assert_stderr --partial "Run with --help"
}

@test "outside a Git repo exits 3" {
  cd "$NOREPO"
  run --separate-stderr "$SCAN" test-flakiness
  assert_failure 3
}

@test "dead-exports without DESCRIPTION/pyproject.toml/requirements.txt exits 3 naming the markers" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  echo "not an R or Python package" >README.md
  run --separate-stderr "$SCAN" dead-exports
  assert_failure 3
  assert_stderr --partial "No DESCRIPTION, pyproject.toml or requirements.txt"
}

# The no-package fixtures below split each scanner trigger into concatenated quotes,
# so a test-flakiness scan of this repository does not report them.

@test "test-flakiness without DESCRIPTION/pyproject.toml/requirements.txt scans test/, not vendored Bats" {
  local fetch='cu''rl http''s://example.invalid'
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  mkdir -p test/bats/bats-core/lib test/test_helper/bats-assert
  printf '%s/vendored-core\n' "$fetch" >test/bats/bats-core/lib/net.bash
  printf '%s/vendored-assert\n' "$fetch" >test/test_helper/bats-assert/net.bash
  printf '%s/own-test\n' "$fetch" >test/own.bats
  run --separate-stderr "$SCAN" test-flakiness
  assert_success
  assert_output --partial "test/own.bats:1:$fetch/own-test"
  refute_output --partial "vendored"
}

@test "R repo with tests/: finds the time candidate" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\n' >DESCRIPTION
  mkdir tests
  printf 'test_that("time", {\n  expect_silent(Sys.time())\n})\n' >tests/test-that.R
  run --separate-stderr "$SCAN" test-flakiness
  assert_success
  assert_output --partial "tests/test-that.R"
}

@test "Python repo: finds the network candidate" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  mkdir tests
  printf 'def test_uses_network():\n    import requests  # noqa\n    return requests.get("https://example.invalid")\n' >tests/test_net.py
  run --separate-stderr "$SCAN" test-flakiness
  assert_success
  assert_output --partial "requests"
}

@test "dead-exports in a requirements.txt-only repo without python3 blocks the __all__ check, exit 6" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'requests\n' >requirements.txt
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" dead-exports
  assert_failure 6
  assert_output --partial "[blocked] Python __all__ exports: tool missing - python3"
  assert_output --partial "Required evidence per removal"
}

# python_fixture - the #148 reproduction: src/fixture exports used and dead_export, a
# sibling module of the package uses dead_export, and only tests/ use used.
python_fixture() {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo" || return
  mkdir -p src/fixture tests
  printf '[project]\nname = "fixture"\n' >pyproject.toml
  printf '__all__ = ["used", "dead_export"]\nfrom .core import used, dead_export\n' >src/fixture/__init__.py
  printf 'def used():\n    return dead_export()\n\n\ndef dead_export():\n    return 1\n' >src/fixture/core.py
  printf 'from fixture import used\n\n\ndef test_used():\n    assert used() == 1\n' >tests/test_fixture.py
  git add -A
}

@test "dead-exports lists a planted dead __all__ export, not one used outside its package" {
  python_fixture
  run --separate-stderr "$SCAN" dead-exports
  assert_success
  assert_output --partial "Python: __all__ entries with no reference outside their package (CANDIDATES, not proof)"
  assert_line "- dead_export  (src/fixture/__init__.py)"
  refute_output --partial "- used"
  refute_output --partial "All checks passed"
  refute_output --partial "[not checked]"
}

@test "dead-exports reads tracked files only: a synced .venv prints no site-packages lines" {
  python_fixture
  local site=.venv/lib/python3.13/site-packages/vendored
  mkdir -p "$site"
  printf '__all__ = ["vendored_export"]\n' >"$site/__init__.py"
  printf 'from fixture import dead_export\n' >"$site/consumer.py"
  run --separate-stderr "$SCAN" dead-exports
  assert_success
  refute_output --partial "site-packages"
  refute_output --partial "vendored_export"
  assert_line "- dead_export  (src/fixture/__init__.py)"
}

@test "dead-exports names a tracked file Python cannot parse as not checked, exit 0" {
  python_fixture
  printf 'print "python 2"\n' >tests/legacy.py
  git add tests/legacy.py
  run --separate-stderr "$SCAN" dead-exports
  assert_success
  assert_output --partial "cannot parse as Python 3: tests/legacy.py"
  assert_output --partial "[not checked] Python __all__ exports: files Python cannot parse or a non-literal __all__ (listed above)"
  assert_line "- dead_export  (src/fixture/__init__.py)"
  assert_stderr --partial "Not checked: 1 check(s)"
}

# #223: an __all__ that is not a list or tuple literal of strings is not checked.
@test "dead-exports names a non-literal __all__ as not checked, not as no candidates" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  mkdir pkg
  printf '[project]\nname = "pkg"\n' >pyproject.toml
  printf '"""Package."""\n__all__ = ["unused_a"] + ["unused_b"]\n' >pkg/__init__.py
  printf '__all__ = ["unused_c"]\n' >pkg/lit.py
  git add -A
  run --separate-stderr "$SCAN" dead-exports
  assert_success
  assert_line "- unused_c  (pkg/lit.py)"
  assert_line "cannot read __all__ (not a literal): pkg/__init__.py:2"
  assert_output --partial "[not checked] Python __all__ exports: files Python cannot parse or a non-literal __all__ (listed above)"
  assert_stderr --partial "Not checked: 1 check(s)"
}

@test "dead-exports flags __all__ from a call, a name or a non-string item, not an annotation" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  mkdir pkg
  printf '[project]\nname = "pkg"\n' >pyproject.toml
  printf '__all__ = list(("unused_a",))\n' >pkg/__init__.py
  printf 'NAMES = ["unused_b"]\n__all__ = NAMES\n' >pkg/named.py
  printf 'X = "x"\n__all__ = ("unused_c", X)\n' >pkg/mixed.py
  printf '__all__: list[str]\n__all__ += ["unused_d"]\n' >pkg/aug.py
  git add -A
  run --separate-stderr "$SCAN" dead-exports
  assert_success
  assert_line "cannot read __all__ (not a literal): pkg/__init__.py:1"
  assert_line "cannot read __all__ (not a literal): pkg/named.py:2"
  assert_line "cannot read __all__ (not a literal): pkg/mixed.py:2"
  assert_line "- unused_c  (pkg/mixed.py)"
  assert_line "- unused_d  (pkg/aug.py)"
  refute_output --partial "pkg/aug.py:1"
  assert_output --partial "[not checked] Python __all__ exports"
}

# two_package_fixture - #382: two packages whose names overlap (foo, foo_bar), repeat (dup),
# are used only inside their package (only_inside) or only in a binary file (in_binary).
two_package_fixture() {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo" || return
  mkdir pkg_a pkg_b
  printf '[project]\nname = "fixture"\n' >pyproject.toml
  printf '__all__ = ["foo", "foo_bar", "only_inside", "in_binary", "dup"]\n' >pkg_a/__init__.py
  printf '__all__ = ["dup", "unused_a"]\nonly_inside = 1\n' >pkg_a/mod.py
  printf '__all__ = ("bar", "unused_b")\n' >pkg_b/__init__.py
  printf 'from pkg_a import foo_bar\nfrom pkg_b import bar\n' >consumer.py
  printf 'in_binary\0\n' >data.bin
  git add -A
}

# git_logging_grep - put a git first on PATH that logs each `git grep` call to $STUB_LOG
# and runs the real git.
git_logging_grep() {
  mkdir -p "${BATS_TEST_TMPDIR}/bin"
  printf '#!/usr/bin/env bash\n[ "$1" = grep ] && echo "git $*" >>"%s"\nexec "%s" "$@"\n' \
    "$STUB_LOG" "$(command -v git)" >"${BATS_TEST_TMPDIR}/bin/git"
  chmod +x "${BATS_TEST_TMPDIR}/bin/git"
  PATH="${BATS_TEST_TMPDIR}/bin:${PATH}"
}

@test "dead-exports candidates match the former one-git-grep-per-name check (#382)" {
  two_package_fixture
  # The check before #382: one `git grep -q -w -F -e <name>` per __all__ entry.
  local expected="" entry value package file
  for entry in "foo pkg_a pkg_a/__init__.py" "foo_bar pkg_a pkg_a/__init__.py" \
    "only_inside pkg_a pkg_a/__init__.py" "in_binary pkg_a pkg_a/__init__.py" \
    "dup pkg_a pkg_a/__init__.py" "dup pkg_a pkg_a/mod.py" "unused_a pkg_a pkg_a/mod.py" \
    "bar pkg_b pkg_b/__init__.py" "unused_b pkg_b pkg_b/__init__.py"; do
    read -r value package file <<<"$entry"
    git grep -q -w -F -e "$value" -- . ":(exclude)$package" || expected+="- $value  ($file)"$'\n'
  done
  run --separate-stderr "$SCAN" dead-exports
  assert_success
  assert_equal "$(grep -E '^- [^ ]+  \(' <<<"$output")" "${expected%$'\n'}"
  assert_equal "${expected%$'\n'}" "- foo  (pkg_a/__init__.py)
- only_inside  (pkg_a/__init__.py)
- dup  (pkg_a/__init__.py)
- dup  (pkg_a/mod.py)
- unused_a  (pkg_a/mod.py)
- unused_b  (pkg_b/__init__.py)"
}

@test "dead-exports runs one git grep per package, not per __all__ name (#382)" {
  two_package_fixture
  git config grep.lineNumber true
  git config grep.column true
  git_logging_grep
  run --separate-stderr "$SCAN" dead-exports
  assert_success
  assert_line "- unused_b  (pkg_b/__init__.py)"
  refute_line "- bar  (pkg_b/__init__.py)"
  [ "$(grep -c '^git grep ' "$STUB_LOG")" -eq 2 ]
  grep -q -- '-- \. :(exclude)pkg_a$' "$STUB_LOG"
  grep -q -- '-- \. :(exclude)pkg_b$' "$STUB_LOG"
}

@test "dead-exports names a failing git grep as not checked, not as no candidates (#382)" {
  two_package_fixture
  mkdir -p "${BATS_TEST_TMPDIR}/bin"
  printf '#!/usr/bin/env bash\n[ "$1" = grep ] && exit 128\nexec "%s" "$@"\n' \
    "$(command -v git)" >"${BATS_TEST_TMPDIR}/bin/git"
  chmod +x "${BATS_TEST_TMPDIR}/bin/git"
  PATH="${BATS_TEST_TMPDIR}/bin:${PATH}" run --separate-stderr "$SCAN" dead-exports
  assert_success
  assert_output --partial "[not checked] Python __all__ exports: the check failed (traceback above)"
  refute_output --partial "- unused_b"
}

@test "no tests/ directory: exit 0, skip noted on stderr, stdout empty" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf '[project]\nname = "popcorn"\n' >pyproject.toml
  run --separate-stderr "$SCAN" test-flakiness
  assert_success
  assert_stderr --partial "[skipped] no tests/ or test/ directory"
  assert_output ""
}

@test "dead-exports in an R package without R exits 6 and still prints the evidence list" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\n' >DESCRIPTION
  run --separate-stderr env PATH="$(bare_path)" "$SCAN" dead-exports
  assert_failure 6
  assert_output --partial "[blocked] R exports: tool missing - Rscript"
  assert_output --partial "Required evidence per removal"
  assert_stderr --partial "Blocked: 1 check(s)"
}

# #193 (mutant #100): the R exports check runs with Rscript in an R package, and only there.
@test "dead-exports in an R package with Rscript runs the R exports check, exit 0" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\n' >DESCRIPTION
  stub Rscript
  run --separate-stderr "$SCAN" dead-exports
  assert_success
  assert_output --partial "R: exported objects with no reference outside R/ (CANDIDATES, not proof)"
  refute_output --partial "[blocked]"
  refute_output --partial "[not checked]"
  assert_output --partial "Required evidence per removal"
  refute_stderr --partial "Not checked"
  run cat "$STUB_LOG"
  assert_output --partial "Rscript -e"
}

# #319: an R error (an unreadable file under tests/, an encoding error) is not an empty list.
@test "dead-exports names a failing R exports check as not checked, exit 0" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  printf 'Package: poppler\n' >DESCRIPTION
  stub Rscript 1
  run --separate-stderr "$SCAN" dead-exports
  assert_success
  assert_output --partial "[not checked] R exports: Rscript exited 1 (error above)"
  assert_output --partial "Required evidence per removal"
  assert_stderr --partial "Not checked: 1 check(s)"
}

@test "dead-exports in a Python-only repo with Rscript on PATH does not run the R exports check" {
  python_fixture
  stub Rscript
  run --separate-stderr "$SCAN" dead-exports
  assert_success
  refute_output --partial "R: exported objects"
  assert_line "- dead_export  (src/fixture/__init__.py)"
  [ ! -s "$STUB_LOG" ]
}

# #193 (mutants #110-#115): each of the six test-flakiness greps prints "none" when it
# finds nothing, and no "none" when it finds something. Triggers are split as above.
@test "test-flakiness prints none in each of the six sections when nothing matches" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  mkdir tests
  printf 'x <- 1\n' >tests/test-plain.R
  run --separate-stderr "$SCAN" test-flakiness
  assert_success
  run grep -cx none <<<"$output"
  assert_output "6"
}

@test "test-flakiness prints no none when every section has a match" {
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo"
  mkdir tests
  {
    printf '%s\n' 'Sys.ti''me()' 'run''if(1)' 'set.se''ed(1)' 'ht''tr::GET' 'mo''ck' 'Sys.sl''eep(1)'
  } >tests/test-all.R
  run --separate-stderr "$SCAN" test-flakiness
  assert_success
  assert_output --partial "Candidates: sleep / timing"
  refute_line "none"
}

@test "the skill, dependency audit reference and plugin README describe exit 6" {
  local plugin="${REPO_ROOT}/plugins/repo-maintenance"
  local skill="$plugin/skills/maintenance-run"
  run grep -F "**Blocked scan (scanner exit 6).**" "$skill/SKILL.md"
  assert_success
  run grep -F 'title `Maintenance scan blocked: <tool or source>`' "$skill/SKILL.md"
  assert_success
  run grep -F '`[blocked]` (exit 6)' "$skill/references/deps-audit.md"
  assert_success
  run grep -Fx "## Exit codes" "$plugin/README.md"
  assert_success
  run grep -Fx "| 6 | blocked: a tool is missing or a source is unreachable |" "$plugin/README.md"
  assert_success
}
