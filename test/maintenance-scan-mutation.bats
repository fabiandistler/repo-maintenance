#!/usr/bin/env bats
# maintenance-scan.sh mutation-survivors (#236): scope, the 300-mutant cap, the dispatch to
# one backend per language, the status markers, the count checks and the sorted findings.
# Backends (#237-#239) are stubs: maintenance-mutation-<lang> next to a copy of the scanner,
# per the contract at the top of maintenance-scan-mutation.sh. Needs git only.

setup() {
  load test_helper
  load scan_helper
  SCANNER_DIR="${BATS_TEST_TMPDIR}/scanner"
  mkdir -p "$SCANNER_DIR"
  cp "$SCAN" "$(dirname "$SCAN")/maintenance-scan-mutation.sh" "$SCANNER_DIR"
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo" || return 1
}

scan() { "${SCANNER_DIR}/maintenance-scan.sh" mutation-survivors; }

# commit WHEN FILE... - one commit dated WHEN (a `date -d` expression; git takes no such text).
commit() {
  local when file
  when="$(date -d "$1" '+%Y-%m-%dT%H:%M:%S')"
  shift
  for file in "$@"; do
    mkdir -p "$(dirname "$file")"
    echo "# ${RANDOM}" >>"$file"
  done
  git add -A
  GIT_AUTHOR_DATE="$when" GIT_COMMITTER_DATE="$when" git commit -qm change
}

# backend LANG STATUS - a stub: logs "LANG ARGS" to $STUB_LOG, prints stdin, exits STATUS.
backend() {
  cat >"${SCANNER_DIR}/$1.out"
  printf '#!/usr/bin/env bash\necho "%s $*" >>"%s"\ncat "%s/%s.out"\nexit %s\n' \
    "$1" "$STUB_LOG" "$SCANNER_DIR" "$1" "$2" >"${SCANNER_DIR}/maintenance-mutation-$1"
  chmod +x "${SCANNER_DIR}/maintenance-mutation-$1"
}

# counts PLANNED FILTERED ASSERTION CRASH TIMEOUT TOOL-ERROR SURVIVED - the count records.
counts() {
  printf 'count planned %s\ncount filtered %s\ncount assertion %s\ncount crash %s\ncount timeout %s\ncount tool-error %s\ncount survived %s\n' "$@"
}

# ran_ok LANG - a backend that ran: 10 planned, 8 killed, 2 survived.
ran_ok() { backend "$1" 0 <<<"$(counts 10 0 5 3 0 0 2)"; }

@test "the scanner vendored without its mutation sibling exits 3" {
  mkdir "${BATS_TEST_TMPDIR}/alone"
  cp "$SCAN" "${BATS_TEST_TMPDIR}/alone/"
  run --separate-stderr "${BATS_TEST_TMPDIR}/alone/maintenance-scan.sh" mutation-survivors
  assert_failure 3
}

@test "first run: sources changed in the last 30 days, most committed first; older changes, tests and other files are out" {
  commit "90 days ago" R/old.R
  commit "5 days ago" R/low.R R/high.R tests/test_low.py README.md
  commit "4 days ago" R/high.R
  ran_ok r
  run --separate-stderr scan
  assert_success
  assert_equal "$(cat "$STUB_LOG")" "r 300 R/high.R R/low.R"
}

@test "later run: sources changed since the newest run record" {
  commit "30 days ago" R/before.R
  commit "10 days ago" R/after.R
  mkdir -p maintenance/runs
  for days in 20 15; do : >"maintenance/runs/$(date -d "$days days ago" +%F)-mutation-survivors.md"; done
  ran_ok r
  run --separate-stderr scan
  assert_equal "$(cat "$STUB_LOG")" "r 300 R/after.R"
}

@test "nothing in scope: one line, exit 0, no backend call" {
  commit "90 days ago" R/old.R
  ran_ok r
  run --separate-stderr scan
  assert_success
  assert_line --partial "[mutation] nothing in scope"
  [ ! -e "$STUB_LOG" ]
}

@test "each language gets what is left of the 300 divided by the languages still to run; what does not fit is deferred (#303)" {
  commit "2 days ago" R/a.R R/b.R tool.py x.sh
  backend r 0 <<<"$(counts 100 0 50 30 0 0 20)
deferred R/b.R"
  backend python 0 <<<"$(counts 40 0 20 10 0 0 10)"
  ran_ok bash
  run --separate-stderr scan
  assert_success
  assert_equal "$(cat "$STUB_LOG")" "r 100 R/a.R R/b.R
python 100 tool.py
bash 160 x.sh"
  assert_line "[mutation] deferred: R/b.R"
  refute_line "[mutation] deferred: x.sh"
  refute_output --partial "deferred (budget)"
}

@test "a first language that fills its share leaves the next one half the cap, not 0 (#303)" {
  commit "2 days ago" a.py b.sh c.sh
  backend python 0 <<<"$(counts 150 0 100 30 0 0 20)"
  backend bash 0 <<<"$(counts 150 0 100 30 0 0 20)"
  run --separate-stderr scan
  assert_success
  assert_equal "$(cat "$STUB_LOG")" "python 150 a.py
bash 150 b.sh c.sh"
  assert_line --partial "[mutation] bash: planned 150"
}

@test "the share of a language that did not run goes to the languages after it (#303)" {
  commit "2 days ago" R/a.R tool.py x.sh
  backend r 11 <<<"canary survived"
  ran_ok python
  ran_ok bash
  run --separate-stderr scan
  assert_equal "$(cat "$STUB_LOG")" "r 100 R/a.R
python 150 tool.py
bash 290 x.sh"
}

@test "a language whose share is 0 is not run and is printed as a budget deferral, apart from skipped and blocked (#303)" {
  sed -i 's/^MUTATION_BUDGET=300$/MUTATION_BUDGET=1/' "${SCANNER_DIR}/maintenance-scan-mutation.sh"
  commit "2 days ago" a.py b.sh c.sh
  ran_ok python
  backend bash 0 <<<"$(counts 1 0 1 0 0 0 0)"
  run --separate-stderr scan
  assert_success
  assert_equal "$(cat "$STUB_LOG")" "bash 1 b.sh c.sh"
  assert_line "[mutation] deferred (budget): python, 1 files"
  assert_line "[mutation] deferred: a.py"
  refute_output --partial "[skipped]"
  refute_output --partial "[blocked]"
}

@test "a deferred-red file is deferred and printed as a red suite after the summary line; a plain deferral is not (#289)" {
  commit "2 days ago" a.sh b.sh c.sh
  backend bash 0 <<<"$(counts 10 0 5 3 0 0 2)
deferred b.sh
deferred-red c.sh"
  run --separate-stderr scan
  assert_success
  assert_line "[mutation] deferred (baseline suite red): c.sh"
  refute_line "[mutation] deferred (baseline suite red): b.sh"
  assert_line "[mutation] deferred: b.sh"
  assert_line "[mutation] deferred: c.sh"
}

@test "a red baseline is skipped, an install failure blocked (exit 6), and the other language still runs" {
  commit "2 days ago" R/a.R tool.py x.sh
  backend python 10 <<<"baseline suite red"
  backend bash 6 <<<"bashtion not installable"
  ran_ok r
  run --separate-stderr scan
  assert_failure 6
  assert_line "[skipped] python: baseline suite red"
  assert_line "[blocked] bash: bashtion not installable"
  assert_stderr --partial "bash: bashtion not installable"
  assert_line --partial "[mutation] r: planned 10"
}

@test "a language with no backend next to the scanner is blocked" {
  commit "2 days ago" R/a.R
  run --separate-stderr scan
  assert_failure 6
  assert_line "[blocked] r: tool missing - maintenance-mutation-r next to the scanner"
}

@test "a failed sanity check or an unknown exit status is not checked, and its findings are dropped" {
  commit "2 days ago" R/a.R
  backend r 11 <<<"$(printf 'canary survived\nfinding\tR/a.R\t3\tM\tx\t')"
  run --separate-stderr scan
  assert_line "[not checked] r: canary survived"
  backend r 1 <<<"boom"
  run --separate-stderr scan
  assert_line "[not checked] r: backend exited 1"
  refute_output --partial "[finding]"
}

@test "the summary line has every count, the filtered reasons and the elapsed time" {
  commit "2 days ago" tool.py
  backend python 0 <<<"$(counts 300 33 107 131 0 0 29)
filtered annotation 30
filtered other 3"
  run --separate-stderr scan
  assert_line --regexp '^\[mutation\] python: planned 300 \| assertion 107 \| crash 131 \| timeout 0 \| tool-error 0 \| survived 29 \| filtered 33 \(annotation 30, other 3\) \| elapsed [0-9]+s$'
}

@test "planned above the budget, counts that do not reconcile, and K = 0 are not checked" {
  commit "2 days ago" tool.py
  backend python 0 <<<"$(counts 301 0 150 100 0 0 51)"
  run --separate-stderr scan
  assert_line "[not checked] python: planned exceeds the mutant budget"
  backend python 0 <<<"$(counts 300 33 107 131 0 0 25)
filtered annotation 33"
  run --separate-stderr scan
  assert_line "[not checked] python: counts do not reconcile"
  backend python 0 <<<"$(counts 10 4 3 2 0 0 1)
filtered annotation 3"
  run --separate-stderr scan
  assert_line "[not checked] python: counts do not reconcile"
  backend python 0 <<<"$(counts 10 0 0 0 4 0 6)"
  run --separate-stderr scan
  assert_line "[not checked] python: K = 0 (sanity check failed)"
  refute_output --partial "[mutation] python:"
}

@test "a missing count, an unknown record or a non-numeric count is not checked" {
  commit "2 days ago" R/a.R
  for output in "count planned 10" "$(counts 10 0 5 3 0 0 2)
whatever" "$(counts 10 0 5 3 0 0 '$((1))')"; do
    backend r 0 <<<"$output"
    run --separate-stderr scan
    assert_line "[not checked] r: backend output malformed"
  done
}

@test "findings of all languages are sorted by file, then numeric line, with the change and the reproduce command" {
  commit "2 days ago" R/a.R tool.py
  backend r 0 <<<"$(counts 10 0 5 3 0 0 2)
$(printf 'finding\tR/a.R\t12\tM2\t`a` -> `b`\tRscript -e run')
$(printf 'finding\tR/a.R\t9\tM1\t`>` -> `>=`\t')"
  backend python 0 <<<"$(counts 9 0 5 3 0 0 1)
$(printf 'finding\ttool.py\t3\tM3\t`True` -> `False`\t')"
  run --separate-stderr scan
  assert_success
  assert_equal "$(grep '^\[finding\]' <<<"$output")" "[finding] r R/a.R:9 M1
[finding] r R/a.R:12 M2
[finding] python tool.py:3 M3"
  assert_line "          \`>\` -> \`>=\`"
  assert_line "          reproduce: Rscript -e run"
}

# backlog ENTRY... - a MAINTENANCE.md whose Backlog holds a bullet per ENTRY, between other
# bullets and sections the scanner must not read.
backlog() {
  {
    printf '## Jobs\n\n- mutation-survivors: not/under/backlog.sh\n\n## Backlog\n\n'
    printf -- '- dependency-updates: other/job.py\n- fix the docs\n'
    local entry
    for entry in "$@"; do printf -- '- mutation-survivors: %s\n' "$entry"; done
    printf '\n## Runs\n\n- mutation-survivors: not/under/runs.sh\n'
  } >MAINTENANCE.md
}

@test "a changed test brings its source in by stem prefix after stripping test_ or test-, even if the source did not change" {
  commit "90 days ago" scripts/maintenance-scan.sh R/foo.R pkg/low.py pkg/low_extra.py
  commit "2 days ago" test/maintenance-scan-dependabot.bats tests/testthat/test-foo.R tests/test_low.py
  ran_ok bash
  ran_ok r
  ran_ok python
  run --separate-stderr scan
  assert_success
  assert_equal "$(cat "$STUB_LOG")" "r 100 R/foo.R
python 145 pkg/low.py
bash 280 scripts/maintenance-scan.sh"
  refute_output --partial "not mapped"
}

@test "a mapped source ranks after the changed sources, and once if both" {
  commit "90 days ago" R/mapped.R
  commit "2 days ago" R/changed.R R/both.R tests/testthat/test-both.R tests/testthat/test-mapped.R
  ran_ok r
  run --separate-stderr scan
  assert_equal "$(cat "$STUB_LOG")" "r 300 R/both.R R/changed.R R/mapped.R"
}

@test "a changed test without a source is reported, never silently skipped; helpers and old tests are not tests" {
  commit "90 days ago" R/unrelated.R tests/test_old.py
  commit "2 days ago" tests/test_runs_due.py test/test_helper.bash tests/conftest.py tests/testthat/test-lonely-two.R
  run --separate-stderr scan
  assert_success
  assert_line "[mutation] not mapped: tests/test_runs_due.py"
  assert_line "[mutation] not mapped: tests/testthat/test-lonely-two.R"
  refute_output --partial "test_helper"
  refute_output --partial "conftest"
  refute_output --partial "test_old"
  assert_line --partial "[mutation] nothing in scope"
}

@test "the Backlog bullets come first, then the churn order; each file once" {
  commit "90 days ago" R/queued.R R/also.R
  commit "2 days ago" R/low.R R/high.R
  commit "1 days ago" R/high.R R/also.R
  backlog R/queued.R R/also.R
  ran_ok r
  run --separate-stderr scan
  assert_success
  assert_equal "$(cat "$STUB_LOG")" "r 300 R/queued.R R/also.R R/high.R R/low.R"
  refute_output --partial "backlog entry gone"
}

@test "Backlog files are run when nothing else changed; only mutation-survivors bullets under Backlog count" {
  commit "90 days ago" R/queued.R other/job.py not/under/backlog.sh not/under/runs.sh
  backlog R/queued.R
  ran_ok r
  run --separate-stderr scan
  assert_success
  refute_output --partial "nothing in scope"
  assert_equal "$(cat "$STUB_LOG")" "r 300 R/queued.R"
}

@test "a Backlog entry that is no longer a source file is reported gone and not passed on" {
  commit "90 days ago" R/queued.R README.md
  commit "2 days ago" R/changed.R
  ln -s queued.R R/link.R
  backlog R/missing.R R/queued.R README.md R/link.R
  ran_ok r
  run --separate-stderr scan
  assert_success
  assert_line "[mutation] backlog entry gone: R/missing.R"
  assert_line "[mutation] backlog entry gone: README.md"
  assert_line "[mutation] backlog entry gone: R/link.R"
  assert_equal "$(cat "$STUB_LOG")" "r 300 R/queued.R R/changed.R"
}

@test "only stale Backlog entries: they are reported and the job has nothing in scope" {
  commit "90 days ago" R/old.R
  backlog R/missing.R
  run --separate-stderr scan
  assert_success
  assert_line "[mutation] backlog entry gone: R/missing.R"
  assert_line --partial "[mutation] nothing in scope"
}

@test "a Backlog file the cap leaves over is deferred again, for the run to keep as a bullet" {
  commit "90 days ago" R/queued.R R/next.R
  backlog R/queued.R R/next.R
  backend r 0 <<<"$(counts 300 0 150 100 0 0 50)
deferred R/next.R"
  run --separate-stderr scan
  assert_line "[mutation] deferred: R/next.R"
}

@test "no MAINTENANCE.md or an empty Backlog adds nothing" {
  commit "2 days ago" R/a.R
  ran_ok r
  run --separate-stderr scan
  assert_success
  printf '## Backlog\n\n*(empty)*\n' >MAINTENANCE.md
  run --separate-stderr scan
  assert_success
  refute_output --partial "backlog"
}

@test "an incomplete language keeps its scoped files while the other languages still run" {
  commit "90 days ago" R/queued.R
  commit "2 days ago" R/changed.R tool.py
  backlog R/queued.R
  ran_ok python
  for status in 6 10 11 1; do
    backend r "$status" <<<"could not measure"
    run --separate-stderr scan
    assert_line "[mutation] deferred: R/queued.R"
    assert_line "[mutation] deferred: R/changed.R"
    assert_line --partial "[mutation] python: planned 10"
    refute_output --partial "[mutation] deferred: tool.py"
  done
}

@test "invalid backend records or a missing backend preserve scoped files" {
  commit "90 days ago" R/queued.R
  backlog R/queued.R
  run --separate-stderr scan
  assert_failure 6
  assert_line "[mutation] deferred: R/queued.R"
  backend r 0 <<<"invalid record"
  run --separate-stderr scan
  assert_line "[not checked] r: backend output malformed"
  assert_line "[mutation] deferred: R/queued.R"
}

@test "a Backlog with CRLF line endings keeps its source files queued" {
  commit "90 days ago" R/queued.R not/under/runs.sh
  backlog R/queued.R
  sed -i 's/$/\r/' MAINTENANCE.md
  ran_ok r
  run --separate-stderr scan
  assert_success
  assert_equal "$(cat "$STUB_LOG")" "r 300 R/queued.R"
}

# shallow_clone DIR - a depth-1 clone of the test repo, origin pointing at it.
shallow_clone() {
  git clone -q --depth 1 "file://${BATS_TEST_TMPDIR}/repo" "$1"
  cd "$1" || return 1
  [ "$(git rev-parse --is-shallow-repository)" = true ]
}

@test "a shallow clone is unshallowed from origin before the churn is counted (#393)" {
  commit "10 days ago" R/z.R
  commit "8 days ago" R/z.R
  commit "5 days ago" R/a.R R/z.R
  shallow_clone "${BATS_TEST_TMPDIR}/shallow"
  ran_ok r
  run --separate-stderr scan
  assert_success
  assert_equal "$(git rev-parse --is-shallow-repository)" false
  # The depth-1 history alone would count each file once: R/a.R R/z.R.
  assert_equal "$(cat "$STUB_LOG")" "r 300 R/z.R R/a.R"
}

@test "a shallow clone that cannot be unshallowed is blocked (exit 6) and runs no backend (#393)" {
  commit "5 days ago" R/a.R R/b.R
  backlog R/a.R
  git add MAINTENANCE.md
  git commit -q -m backlog
  shallow_clone "${BATS_TEST_TMPDIR}/shallow"
  git remote set-url origin "file://${BATS_TEST_TMPDIR}/gone"
  ran_ok r
  run --separate-stderr scan
  assert_failure 6
  assert_line "[blocked] mutation-survivors: shallow clone, git fetch --unshallow origin failed: churn not counted"
  [ ! -e "$STUB_LOG" ]
  # The Backlog stays as it is; files that only the window would bring are not deferred.
  assert_line "[mutation] deferred: R/a.R"
  refute_line "[mutation] deferred: R/b.R"
}

@test "MAINTENANCE_NO_FETCH=1 blocks a shallow clone without fetching (#393)" {
  commit "5 days ago" R/a.R
  shallow_clone "${BATS_TEST_TMPDIR}/shallow"
  ran_ok r
  MAINTENANCE_NO_FETCH=1 run --separate-stderr scan
  assert_failure 6
  assert_line "[blocked] mutation-survivors: shallow clone, fetch off (MAINTENANCE_NO_FETCH=1): churn not counted"
  assert_equal "$(git rev-parse --is-shallow-repository)" true
  [ ! -e "$STUB_LOG" ]
}

@test "a run record of a shallow-clone block does not move the window (#393)" {
  commit "30 days ago" R/before.R
  commit "10 days ago" R/after.R
  mkdir -p maintenance/runs
  : >"maintenance/runs/$(date -d "20 days ago" +%F)-mutation-survivors.md"
  printf -- '- output: report (blocked: shallow clone)\n' >"maintenance/runs/$(date -d "5 days ago" +%F)-mutation-survivors.md"
  ran_ok r
  run --separate-stderr scan
  assert_equal "$(cat "$STUB_LOG")" "r 300 R/after.R"
}
