#!/usr/bin/env bats
# maintenance-mutation-r (#237) end to end: the wrapper and maintenance-mutation-r.R with real
# Rscript against the muttest stand-in in test/fixtures/muttest-stub (no network, no
# treesitter): counts, findings, deferral, confirmation against the full suite, budget
# and the exit codes of the contract. Skipped where Rscript or R6 is missing.

setup_file() {
  command -v Rscript >/dev/null && Rscript -e 'quit(status = !requireNamespace("R6", quietly = TRUE))' || return 0
  mkdir -p "${BATS_FILE_TMPDIR}/lib"
  R CMD INSTALL --no-docs --library="${BATS_FILE_TMPDIR}/lib" "${BATS_TEST_DIRNAME}/fixtures/muttest-stub" >/dev/null 2>&1
}

setup() {
  load test_helper
  [ -d "${BATS_FILE_TMPDIR}/lib/muttest" ] || skip "Rscript with R6 is needed"
  BACKEND="${REPO_ROOT}/plugins/repo-maintenance/assets/maintenance-mutation-r"
  export R_LIBS="${BATS_FILE_TMPDIR}/lib"
  mkdir -p "${BATS_TEST_TMPDIR}/pkg/R" "${BATS_TEST_TMPDIR}/pkg/tests/testthat"
  cd "${BATS_TEST_TMPDIR}/pkg" || return 1
  # Four mutants in the order the stand-in plans them: > to >= survives, > to < is an
  # assertion kill, == to != makes same(1) stop (a crash), + to - is an assertion kill.
  printf '%s\n' 'cmp <- function(a, b) a > b' 'same <- function(a) if (a == 1) "one" else stop("not one")' 'inc <- function(a) a + 1' >R/x.R
  printf '%s\n' 'expect(cmp(2, 1)); expect(!cmp(1, 2))' 'expect(same(1) == "one")' 'expect(inc(1) == 2)' >tests/testthat/test-x.R
  echo 'dbl <- function(a) a + a' >R/y.R
}

# counts - the count records of the last run, sorted, on one line.
counts() { grep '^count' <<<"$output" | sort | paste -sd' ' | sed 's/count //g'; }

@test "counts the kills by kind and reports the survivor with change and reproduce command" {
  run --separate-stderr "$BACKEND" 300 R/x.R
  assert_success
  assert_equal "$(counts)" "assertion 2 crash 1 filtered 0 planned 4 survived 1 timeout 0 tool-error 0"
  finding="$(grep '^finding' <<<"$output")"
  assert_equal "$(cut -f1-3 <<<"$finding")" "$(printf 'finding R/x.R\t1\t> to >=')"
  assert_equal "$(cut -f4 <<<"$finding")" '`cmp <- function(a, b) a > b` -> `cmp <- function(a, b) a >= b`'
  assert_equal "$(cut -f5 <<<"$finding")" "Rscript -e 'library(muttest); plan <- muttest_plan(c(comparison_operators(), arithmetic_operators()), \"R/x.R\"); muttest(plan[1, ], test_strategy = FullTestStrategy\$new(), timeout = Inf)'"
}

@test "a survivor of the file's own tests that another test file kills is no finding" {
  echo 'expect(!cmp(1, 1))' >tests/testthat/test-other.R
  run --separate-stderr "$BACKEND" 300 R/x.R
  assert_equal "$(counts)" "assertion 3 crash 1 filtered 0 planned 4 survived 0 timeout 0 tool-error 0"
}

@test "a file without a test file of its own is run against the full suite" {
  echo 'expect(dbl(2) == 4)' >>tests/testthat/test-x.R
  run --separate-stderr "$BACKEND" 300 R/y.R
  assert_equal "$(counts)" "assertion 1 crash 0 filtered 0 planned 1 survived 0 timeout 0 tool-error 0"
}

@test "a file that does not fit the budget is deferred whole, and so are the files after it" {
  run --separate-stderr "$BACKEND" 4 R/x.R R/y.R
  assert_line "count planned 4"
  assert_line "deferred R/y.R"
}

@test "a first file over the budget is cut to it, the rest is deferred" {
  run --separate-stderr "$BACKEND" 2 R/x.R R/y.R
  assert_line "count planned 2"
  assert_line "deferred R/y.R"
}

@test "red baseline: exit 10 with the reason first" {
  echo 'expect(FALSE)' >tests/testthat/test-red.R
  run --separate-stderr "$BACKEND" 300 R/x.R
  assert_failure 10
  assert_line --index 0 --partial "baseline suite is red"
}

@test "no tests/testthat: exit 10" {
  rm -r tests
  run --separate-stderr "$BACKEND" 300 R/x.R
  assert_failure 10
  assert_line --index 0 --partial "tests/testthat"
}

@test "a timed out mutant exhausts the run budget: exit 11, no kill counts" {
  MUTTEST_STUB_TIMEOUT=1 run --separate-stderr "$BACKEND" 300 R/x.R
  assert_failure 11
  assert_output --partial "run budget exhausted"
  refute_output --partial "count assertion"
}

@test "no mutants in the files: exit 11 with that reason" {
  echo 'k <- 1' >R/z.R
  run --separate-stderr "$BACKEND" 300 R/z.R
  assert_failure 11
  assert_line --index 0 --partial "no mutants"
}

@test "the whole-run budget is (mutants / workers) x 10 x baseline seconds, at least 60 s" {
  export MUTTEST_STUB_LOG="${BATS_TEST_TMPDIR}/calls"
  run --separate-stderr "$BACKEND" 300 R/x.R
  # Narrowed run and confirmation: a baseline of a few ms is under the floor.
  assert_equal "$(cut -d' ' -f1 "$MUTTEST_STUB_LOG" | sort -u)" "60000"
  budget() { Rscript -e "source('${REPO_ROOT}/plugins/repo-maintenance/assets/maintenance-mutation-r.R'); cat(run_budget_ms($1))"; }
  assert_equal "$(budget '20, 4, 30')" "1500000"
  assert_equal "$(budget '21, 4, 30')" "1800000"
}

@test "an unapplied canary mutation stops the run before measuring target mutants" {
  export MUTTEST_STUB_LOG="${BATS_TEST_TMPDIR}/calls"
  snapshot() { find . -type f -print0 | sort -z | xargs -0 sha256sum; }
  before="$(snapshot)"
  MUTTEST_STUB_SKIP_CANARY=1 run --separate-stderr "$BACKEND" 300 R/x.R
  assert_failure 11
  assert_line "muttest canary was not killed by its assertion"
  refute_output --partial "count assertion"
  assert_equal "$(wc -l <"$MUTTEST_STUB_LOG")" "1"
  assert_equal "$(snapshot)" "$before"
}

@test "a muttest no library has is installed from the pinned tarball into a temporary library" {
  unset R_LIBS
  Rscript -e 'quit(status = requireNamespace("muttest", quietly = TRUE))' 2>/dev/null ||
    skip "muttest is installed outside the test library"
  # The stand-in as CRAN's tarball, a wrapper copy pinned to its SHA-256, and a curl that
  # serves it, so the install code runs in real R without the network.
  mkdir -p "${BATS_TEST_TMPDIR}/cran" "${BATS_TEST_TMPDIR}/assets" "${BATS_TEST_TMPDIR}/bin"
  cp -r "${BATS_TEST_DIRNAME}/fixtures/muttest-stub" "${BATS_TEST_TMPDIR}/cran/muttest"
  tar -czf "${BATS_TEST_TMPDIR}/cran/muttest_0.3.0.tar.gz" -C "${BATS_TEST_TMPDIR}/cran" muttest
  sha="$({ sha256sum "${BATS_TEST_TMPDIR}/cran/muttest_0.3.0.tar.gz" 2>/dev/null || shasum -a 256 "${BATS_TEST_TMPDIR}/cran/muttest_0.3.0.tar.gz"; } | cut -d' ' -f1)"
  sed -E "s/^MUTTEST_SHA256=.*/MUTTEST_SHA256=\"$sha\"/" "$BACKEND" >"${BATS_TEST_TMPDIR}/assets/maintenance-mutation-r"
  cp "${BACKEND}.R" "${BATS_TEST_TMPDIR}/assets/"
  chmod +x "${BATS_TEST_TMPDIR}/assets/maintenance-mutation-r"
  printf '#!/usr/bin/env bash\ncp "%s" "$3"\n' "${BATS_TEST_TMPDIR}/cran/muttest_0.3.0.tar.gz" >"${BATS_TEST_TMPDIR}/bin/curl"
  chmod +x "${BATS_TEST_TMPDIR}/bin/curl"
  PATH="${BATS_TEST_TMPDIR}/bin:${PATH}" run --separate-stderr "${BATS_TEST_TMPDIR}/assets/maintenance-mutation-r" 300 R/x.R
  assert_success
  assert_equal "$(counts)" "assertion 2 crash 1 filtered 0 planned 4 survived 1 timeout 0 tool-error 0"
}
