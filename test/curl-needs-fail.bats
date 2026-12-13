#!/usr/bin/env bats
# The curl-needs-fail pygrep hook in fragments/shell.yaml (#371): runs the
# hook block from the fragment through prek on fixture scripts. Offline: a
# repo: local pygrep hook needs no clone.

setup() {
  load test_helper
  command -v prek >/dev/null ||
    fail "prek not on PATH; scripts/maintenance-baseline.sh runs this with the pinned version"
  new_repo "${BATS_TEST_TMPDIR}/repo"
  cd "${BATS_TEST_TMPDIR}/repo" || return
  # Only the hook's own block, so prek clones none of the remote shell hooks.
  {
    echo 'repos:'
    sed -n '/^  # curl exits 0/,/^        types: \[shell\]$/p' \
      "${REPO_ROOT}/plugins/repo-maintenance/skills/prek-hooks/references/fragments/shell.yaml"
  } >.pre-commit-config.yaml
  grep -q 'id: curl-needs-fail' .pre-commit-config.yaml
}

# script FILE LINE... - a bash script with the given lines, staged. The lines
# spell curl as CURL, so the hook does not flag this test file itself.
script() {
  local file="$1"
  shift
  {
    echo '#!/bin/bash'
    printf '%s\n' "${@//CURL/curl}"
  } >"$file"
  git add -- "$file"
}

@test "curl without -f fails the hook and names the line" {
  script bad.sh 'CURL -o out URL'
  run prek run curl-needs-fail --files bad.sh
  assert_failure
  assert_output --partial 'bad.sh:2:curl -o out URL'
}

@test "curl -fsSL passes the hook" {
  script good.sh 'CURL -fsSL URL -o out'
  run prek run curl-needs-fail --files good.sh
  assert_success
}

@test "curl in command position without -f: every line is a hit" {
  script calls.sh \
    'x=$(CURL -s URL)' \
    'CURL --form a=b URL' \
    'if ! CURL -s URL; then :; fi' \
    'echo a | CURL -d @- URL' \
    'true && sudo CURL URL' \
    'CURL -sSL URL | tar -xzf -' \
    'CURL -o x URL && rm -f y' \
    'CURL --fail-early URL'
  run prek run curl-needs-fail --files calls.sh
  assert_failure
  local n
  for n in 2 3 4 5 6 7 8 9; do
    assert_output --partial "calls.sh:${n}:"
  done
}

@test "a # that starts no comment does not hide the call" {
  script hashes.sh \
    '[ $# -gt 0 ] && CURL -s "$1"' \
    'n=${#urls[@]}; CURL -s "$u"' \
    'u="https://x/#a"; CURL -s "$u"'
  run prek run curl-needs-fail --files hashes.sh
  assert_failure
  local n
  for n in 2 3 4; do
    assert_output --partial "hashes.sh:${n}:"
  done
}

@test "-f spellings, comments, dependency checks and curl as a word pass" {
  script quiet.sh \
    'CURL -sSf URL' \
    'CURL -s -f URL' \
    'CURL --fail-with-body URL' \
    'CURL --fail URL | tar -xzf -' \
    'CURL -sS URL --fail' \
    '# needs CURL' \
    'true # CURL -s URL' \
    'command -v CURL' \
    'which CURL' \
    'hash CURL' \
    'CURL -s URL \' \
    '  -o out' \
    'echo "CURL $*"' \
    "grep -q '^CURL' log" \
    'echo "renv or CURL not installed"' \
    "grep -E 'httr|CURL|urllib' x" \
    'chmod +x bin/CURL'
  run prek run curl-needs-fail --files quiet.sh
  assert_success
}

@test "known false alarms stay hits until the regex is narrowed" {
  script alarms.sh \
    'echo "if CURL fails"' \
    'echo "install it (CURL or wget)"' \
    'die "wget | CURL missing"' \
    'CURL -s "https://x?a=1&b=2" -f'
  run prek run curl-needs-fail --files alarms.sh
  assert_failure
  local n
  for n in 2 3 4 5; do
    assert_output --partial "alarms.sh:${n}:"
  done
}
