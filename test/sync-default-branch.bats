#!/usr/bin/env bats
# sync-default-branch.sh: a clean checkout on a feature branch, a detached HEAD
# or a stale default branch ends on origin's default branch, fast-forwarded; a
# dirty tree, untracked files or a diverged local default branch exit 4 without
# switching; exit codes 2, 3 and 6, with git's own error shown before the
# exit-6 message. Needs git only; origin is a local bare repo.

setup() {
  load test_helper
  SYNC="${REPO_ROOT}/plugins/repo-maintenance/skills/maintenance-run/references/sync-default-branch.sh"
  ORIGIN="${BATS_TEST_TMPDIR}/origin.git"
  SEED="${BATS_TEST_TMPDIR}/seed"
  CLONE="${BATS_TEST_TMPDIR}/clone"
  new_repo "$SEED" README.md
  git -C "$SEED" branch -q -M trunk
  git clone -q --bare "$SEED" "$ORIGIN"
  git clone -q "$ORIGIN" "$CLONE"
  git -C "$CLONE" config user.email test@example.com
  git -C "$CLONE" config user.name test
  cd "$CLONE" || return
}

# origin_advances - a new commit on origin's trunk, pushed from the seed repo.
origin_advances() {
  echo "# newer" >>"${SEED}/README.md"
  git -C "$SEED" commit -qam newer
  git -C "$SEED" push -q "$ORIGIN" trunk
  git -C "$SEED" rev-parse HEAD
}

# on_feature_branch - the branch an earlier session left checked out after
# opening its PR: one commit of its own, nothing uncommitted.
on_feature_branch() {
  git switch -q -c feat/left-behind
  echo "# feature" >feature.md
  git add feature.md
  git commit -qm feature
}

@test "--help lists the exit codes and points to the plugin-wide table" {
  [ -x "$SYNC" ]
  run --separate-stderr "$SYNC" --help
  assert_success
  assert_line "  4  refused, nothing switched: the working tree has changes or untracked"
  assert_output --partial 'Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md'
}

@test "unknown argument exits 2" {
  run --separate-stderr "$SYNC" --force
  assert_failure 2
  assert_stderr "Unknown argument: --force (see --help)"
}

@test "outside a Git repository exits 3" {
  cd "$BATS_TEST_TMPDIR" || return
  run --separate-stderr "$SYNC"
  assert_failure 3
}

@test "a repository without origin exits 3" {
  git remote remove origin
  run --separate-stderr "$SYNC"
  assert_failure 3
  assert_stderr --partial "No remote origin"
}

@test "a clean feature branch is switched to the default branch and fast-forwarded, in one line" {
  on_feature_branch
  local newer
  newer=$(origin_advances)
  run --separate-stderr "$SYNC"
  assert_success
  assert_output "Switched from feat/left-behind to trunk (clean tree) and fast-forwarded it to origin/trunk."
  assert_equal "$(git branch --show-current)" trunk
  assert_equal "$(git rev-parse HEAD)" "$newer"
  # The left-behind branch and its commit are kept.
  git rev-parse -q --verify refs/heads/feat/left-behind
}

@test "on the default branch it only fast-forwards and prints nothing" {
  local newer
  newer=$(origin_advances)
  run --separate-stderr "$SYNC"
  assert_success
  assert_output ""
  assert_equal "$(git rev-parse HEAD)" "$newer"
}

@test "a detached HEAD is switched to the default branch" {
  git switch -q --detach HEAD
  run --separate-stderr "$SYNC"
  assert_success
  assert_output "Switched from detached HEAD to trunk (clean tree) and fast-forwarded it to origin/trunk."
  assert_equal "$(git branch --show-current)" trunk
}

@test "a default branch with no local copy is created from origin" {
  on_feature_branch
  git branch -q -D trunk
  run --separate-stderr "$SYNC"
  assert_success
  assert_equal "$(git branch --show-current)" trunk
  assert_equal "$(git rev-parse HEAD)" "$(git rev-parse refs/remotes/origin/trunk)"
}

@test "a modified file exits 4, names the reason and switches nothing" {
  on_feature_branch
  echo "# edit" >>feature.md
  run --separate-stderr "$SYNC"
  assert_failure 4
  assert_stderr --partial "Working tree not clean (1 changed or untracked paths)"
  assert_equal "$(git branch --show-current)" feat/left-behind
  run git status --porcelain
  assert_output " M feature.md"
}

@test "an untracked file exits 4 too" {
  on_feature_branch
  echo "# draft" >draft.md
  run --separate-stderr "$SYNC"
  assert_failure 4
  assert_equal "$(git branch --show-current)" feat/left-behind
}

@test "a local default branch with commits origin lacks exits 4 and switches nothing" {
  git commit -q --allow-empty -m local-only
  on_feature_branch
  origin_advances >/dev/null
  run --separate-stderr "$SYNC"
  assert_failure 4
  assert_stderr --partial "Local trunk has commits origin/trunk does not have"
  assert_equal "$(git branch --show-current)" feat/left-behind
}

@test "an unreachable origin exits 6" {
  on_feature_branch
  git remote set-url origin "${BATS_TEST_TMPDIR}/missing.git"
  run --separate-stderr "$SYNC"
  assert_failure 6
  assert_equal "$(git branch --show-current)" feat/left-behind
}

@test "an unreachable origin prints git's own error before the script's message" {
  git remote set-url origin "${BATS_TEST_TMPDIR}/missing.git"
  run --separate-stderr "$SYNC"
  assert_failure 6
  assert_stderr --partial "does not appear to be a git repository"
  [[ "${stderr_lines[0]}" == *"does not appear to be a git repository"* ]]
  assert_equal "${stderr_lines[${#stderr_lines[@]} - 1]}" \
    "Could not read origin's default branch (git ls-remote --symref origin HEAD)."
}

@test "an empty origin exits 6 with the script's message only" {
  git init -q --bare "${BATS_TEST_TMPDIR}/empty.git"
  git remote set-url origin "${BATS_TEST_TMPDIR}/empty.git"
  run --separate-stderr "$SYNC"
  assert_failure 6
  assert_stderr "Could not read origin's default branch (git ls-remote --symref origin HEAD)."
}
