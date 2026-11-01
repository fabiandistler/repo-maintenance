#!/usr/bin/env bash
# fix-artipacked.sh - sets `persist-credentials: false` on the actions/checkout
# steps of the repo's workflows in the bootstrap PR, the fix for zizmor's
# artipacked audit, which the gate runs at medium severity.
#
# A job whose later steps push with the credentials checkout left in .git/config
# would break without them, so its checkouts stay as they are and are printed
# for the PR description. JamesIves/github-pages-deploy-action (the r-lib
# pkgdown template) is not such a step: it pushes to
# https://x-access-token:<token>@github.com/<repo>.git with its own `token`
# input, default github.token (src/util.ts generateRepositoryPath, action.yml,
# v4.5.0 and v4.8.0).
# Tests: test/fix-artipacked.bats.
#
# Invocation and exit codes: usage() below, or --help.

set -euo pipefail

usage() {
  cat <<'EOF'
Usage: fix-artipacked.sh
Adds `persist-credentials: false` to every actions/checkout step in
.github/workflows/*.yml and *.yaml that does not set persist-credentials,
under the step's `with:` (written when the step has none). A checkout stays
unchanged when a later step of the same job uses the persisted credentials:
a run: line with git push, pull, fetch, remote, ls-remote or submodule, or
pkgdown::deploy_to_branch; or one of the actions
stefanzweifel/git-auto-commit-action, EndBug/add-and-commit,
ad-m/github-push-action, peter-evans/create-pull-request, r-lib/actions/pr-push,
r-lib/actions/pr-fetch. A checkout that sets persist-credentials to anything
but false, or whose with: is a flow mapping ({...}), also stays unchanged.
Prints one line per changed checkout ("Fixed: FILE:LINE (job JOB)") and one per
checkout left unchanged ("Kept: FILE:LINE (job JOB): REASON"); the Kept lines
go into the PR description.
Run from anywhere inside the target Git repo.
  -h, --help  this text
Exit codes:
  0  at least one checkout changed
  2  unknown argument
  3  not a Git repository
  5  no checkout to change (none found, all set, or all kept)
Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md
(repo fabiandistler/repo-maintenance).
EOF
}

if [[ $# -gt 0 ]]; then
  case "$1" in
    -h | --help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1 (see --help)" >&2
      exit 2
      ;;
  esac
fi

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "Not a Git repository." >&2
  exit 3
}
cd "$ROOT"

# The awk program reads one workflow, prints it with the insertions to stdout
# and appends the Fixed/Kept lines to the file named by `report`. It reads the block
# YAML GitHub's own templates use: `jobs:` at column 0, each step a `- ` item
# under a job's `steps:`, keys of a step aligned after its dash.
# shellcheck disable=SC2016 # $0 and friends are awk's, not the shell's
FIX_AWK='
function indent_of(s) { match(s, /^ */); return RLENGTH }
function blank(s) { return s ~ /^[ \t]*(#.*)?$/ }
function value_of(s) {
  sub(/^ *(- +)?[A-Za-z_-]+:[ \t]*/, "", s)
  sub(/[ \t]+#.*$/, "", s)
  gsub(/^["\047]|["\047]$/, "", s)
  return s
}
function pad(n,   s) { s = ""; while (n-- > 0) s = s " "; return s }
# uses_credentials(TEXT) - does a step with this text use the persisted
# checkout credentials? TEXT is the step, lines joined by newlines.
function uses_credentials(text) {
  if (text ~ /(^|[^A-Za-z0-9_-])git[ \t]+([^\n|;&]*[ \t])?(push|pull|fetch|remote|ls-remote|submodule)([ \t]|\n|$)/) return "a later step runs a git command that talks to the remote"
  if (text ~ /deploy_to_branch/) return "a later step runs pkgdown::deploy_to_branch, which pushes with git"
  if (tolower(text) ~ /uses:[ \t]*["\047]?(stefanzweifel\/git-auto-commit-action|endbug\/add-and-commit|ad-m\/github-push-action|peter-evans\/create-pull-request|r-lib\/actions\/pr-push|r-lib\/actions\/pr-fetch)@/) return "a later step uses an action that pushes with the checkout credentials"
  return ""
}
{ line[NR] = $0 }
END {
  in_jobs = 0; job_indent = -1; in_steps = 0; n = 0; jobn = 0
  for (i = 1; i <= NR; i++) {
    l = line[i]
    if (blank(l)) continue
    ind = indent_of(l)
    if (ind == 0) {
      in_jobs = (l ~ /^jobs:[ \t]*(#.*)?$/); job_indent = -1; in_steps = 0
      continue
    }
    if (!in_jobs) continue
    if (job_indent < 0) job_indent = ind
    if (ind <= job_indent) {
      jobn++; job_name[jobn] = l; sub(/^ */, "", job_name[jobn]); sub(/:.*/, "", job_name[jobn])
      in_steps = 0
      continue
    }
    if (in_steps && (ind < steps_indent || (ind == steps_indent && l !~ /^ *-( |$)/))) in_steps = 0
    if (!in_steps) {
      if (l ~ /^ *steps:[ \t]*(#.*)?$/) { in_steps = 1; steps_indent = ind; dash = -1 }
      continue
    }
    if (dash < 0) dash = ind
    if (ind == dash && l ~ /^ *-( |$)/) {
      n++; first[n] = i; job_of[n] = jobn
      match(l, /^ *- +/); key[n] = RLENGTH
    }
    if (n > 0 && job_of[n] == jobn) last[n] = i
  }

  for (s = 1; s <= n; s++) {
    text[s] = ""; checkout[s] = 0; uses_line[s] = 0; with_line[s] = 0
    for (i = first[s]; i <= last[s]; i++) {
      text[s] = text[s] line[i] "\n"
      l = line[i]
      at_key = (i == first[s] || (!blank(l) && indent_of(l) == key[s]))
      if (!at_key) continue
      if (l ~ /^ *(- +)?uses:/) {
        uses_line[s] = i
        if (value_of(l) ~ /^actions\/checkout@/) checkout[s] = 1
      }
      if (l ~ /^ *(- +)?with:/) with_line[s] = i
    }
  }

  for (s = 1; s <= n; s++) {
    if (!checkout[s]) continue
    where = FILENAME_ ":" uses_line[s] " (job " job_name[job_of[s]] ")"
    reason = ""
    w = with_line[s]
    child = key[s] + 2; last_child = w; persist = ""
    if (w) {
      if (value_of(line[w]) != "") {
        if (line[w] ~ /persist-credentials:[ \t]*false/) continue
        reason = "with: is a flow mapping; add persist-credentials: false by hand"
      } else {
        child = -1
        for (i = w + 1; i <= last[s]; i++) {
          if (blank(line[i])) continue
          if (indent_of(line[i]) <= key[s]) break
          if (child < 0) child = indent_of(line[i])
          last_child = i
          if (indent_of(line[i]) == child && line[i] ~ /^ *persist-credentials:/) persist = value_of(line[i])
        }
        if (child < 0) child = key[s] + 2
      }
    }
    if (persist == "false") continue
    if (reason == "" && persist != "") reason = "persist-credentials is set to " persist
    if (reason == "")
      for (t = s + 1; t <= n && job_of[t] == job_of[s]; t++)
        if ((reason = uses_credentials(text[t])) != "") break
    if (reason != "") { print "Kept: " where ": " reason >> report; continue }
    if (w) ins[last_child] = pad(child) "persist-credentials: false"
    else ins[uses_line[s]] = pad(key[s]) "with:\n" pad(key[s] + 2) "persist-credentials: false"
    print "Fixed: " where >> report
  }

  for (i = 1; i <= NR; i++) {
    print line[i]
    if (i in ins) print ins[i]
  }
}'

report="$(mktemp)"
trap 'rm -f -- "$report" "${fixed_workflow:-}"' EXIT
changed=0
shopt -s nullglob
for workflow in .github/workflows/*.yml .github/workflows/*.yaml; do
  fixed_workflow="$(mktemp)"
  awk -v report="$report" -v FILENAME_="$workflow" "$FIX_AWK" "$workflow" >"$fixed_workflow"
  if cmp -s -- "$workflow" "$fixed_workflow"; then
    rm -f -- "$fixed_workflow"
  else
    # cat keeps the file's mode and inode; mv would replace them.
    cat -- "$fixed_workflow" >"$workflow"
    rm -f -- "$fixed_workflow"
    changed=1
  fi
done
cat -- "$report"
if [[ $changed -eq 0 ]]; then
  echo "Nothing to change: no checkout without persist-credentials that is safe to fix." >&2
  exit 5
fi
