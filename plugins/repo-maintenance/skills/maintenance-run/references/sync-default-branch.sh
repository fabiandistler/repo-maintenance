#!/usr/bin/env bash
# sync-default-branch.sh - precondition 1 of a maintenance run: a clean working
# tree on the up-to-date default branch. A clean checkout left on another
# branch, typically the feature branch an earlier session opened a PR from, is
# switched to the default branch by the run itself instead of stopping it; a
# dirty tree still stops it, since switching could carry or lose someone's
# changes.
# Tests: test/sync-default-branch.bats.
#
# Invocation and exit codes: usage() below, or --help.

set -euo pipefail

usage() {
  cat <<'EOF'
Usage: sync-default-branch.sh
Puts a clean checkout on origin's default branch, fast-forwarded to
origin/<default>. On another branch or a detached HEAD it switches first and
prints one line saying so; on the default branch it prints nothing. It never
stashes, commits, resets or deletes anything.
Run from anywhere inside the target Git repo.
  -h, --help  this text
Exit codes:
  0  on the default branch, fast-forwarded to origin
  2  unknown argument
  3  not a Git repository, or no remote origin
  4  refused, nothing switched: the working tree has changes or untracked
     files, or the local default branch has commits origin does not have
  6  origin unreachable: its default branch could not be read or fetched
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

git rev-parse --git-dir >/dev/null 2>&1 || {
  echo "Not a Git repository." >&2
  exit 3
}
git remote get-url origin >/dev/null 2>&1 || {
  echo "No remote origin: the default branch is origin's HEAD." >&2
  exit 3
}

changed=$(git status --porcelain | wc -l)
if ((changed > 0)); then
  echo "Working tree not clean (${changed// /} changed or untracked paths): commit, stash or remove them, then rerun. Nothing was switched." >&2
  exit 4
fi

# git's own stderr passes through, before the message below: an auth failure, a
# wrong URL and an empty remote need different fixes.
default=$(git ls-remote --symref origin HEAD |
  awk '$1 == "ref:" && $3 == "HEAD" { sub("^refs/heads/", "", $2); print $2 }') || true
[ -n "$default" ] || {
  echo "Could not read origin's default branch (git ls-remote --symref origin HEAD)." >&2
  exit 6
}
git fetch -q origin || {
  echo "git fetch origin failed." >&2
  exit 6
}

if git show-ref --verify -q "refs/heads/${default}" &&
  ! git merge-base --is-ancestor "refs/heads/${default}" "refs/remotes/origin/${default}"; then
  echo "Local ${default} has commits origin/${default} does not have: it cannot be fast-forwarded. Nothing was switched." >&2
  exit 4
fi

current=$(git branch --show-current)
[ "$current" = "$default" ] || git switch -q "$default"
git merge -q --ff-only "refs/remotes/origin/${default}"
[ "$current" = "$default" ] ||
  echo "Switched from ${current:-detached HEAD} to ${default} (clean tree) and fast-forwarded it to origin/${default}."
