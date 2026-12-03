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

@test "the budget is 300 and shrinks by what each language planned; what does not fit is deferred" {
  commit "2 days ago" R/a.R R/b.R tool.py x.sh
  backend r 0 <<<"$(counts 200 0 100 60 0 0 40)
deferred R/b.R"
  backend python 0 <<<"$(counts 100 0 50 30 0 0 20)"
  ran_ok bash
  run --separate-stderr scan
  assert_equal "$(cat "$STUB_LOG")" "r 300 R/a.R R/b.R
python 100 tool.py"
  assert_line "[mutation] deferred: R/b.R"
  assert_line "[mutation] deferred: x.sh"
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
