#!/usr/bin/env bats
# setup-dependabot.sh: the ecosystems it finds at the repo root, the config it
# writes, the append to an existing config (only in the one shape it accepts;
# any other shape is refused with exit 4 and left untouched), and the exit
# codes 2, 3 and 5. Needs git only.

setup() {
  load test_helper
  SETUP_DEPENDABOT="${REPO_ROOT}/plugins/repo-maintenance/skills/maintenance-run/references/setup-dependabot.sh"
  REPO="${BATS_TEST_TMPDIR}/repo"
}

# ecosystems FILE - the package-ecosystem values in FILE, space-separated.
ecosystems() {
  sed -nE 's/^ *- package-ecosystem: "?([a-z-]+)"?$/\1/p' "$1" | paste -sd ' ' -
}

@test "--help lists the exit codes and points to the plugin-wide table" {
  [ -x "$SETUP_DEPENDABOT" ]
  run --separate-stderr "$SETUP_DEPENDABOT" --help
  assert_success
  assert_line "  4  existing config in another shape: nothing written, entries printed"
  assert_output --partial 'Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md'
}

@test "R repo: only the github-actions entry, weekly with a 7-day cooldown" {
  new_repo "$REPO" DESCRIPTION R/hello.R
  cd "$REPO"
  run --separate-stderr "$SETUP_DEPENDABOT"
  assert_success
  assert_output "Written: .github/dependabot.yml (github-actions)"
  run diff -u - .github/dependabot.yml <<'EOF'
# Keeps the SHA-pinned actions current (zizmor's unpinned-uses audit blocks tag refs).
# zizmor's dependabot-cooldown audit fails a cooldown under 7 days.
version: 2
updates:
  - package-ecosystem: github-actions
    directory: /
    schedule:
      interval: weekly
    cooldown:
      default-days: 7
    groups:
      actions:
        patterns: ["*"]
EOF
  assert_success
}

@test "every root manifest gets its ecosystem; package groups leave majors out" {
  new_repo "$REPO" pyproject.toml uv.lock package.json Cargo.toml Dockerfile .devcontainer/devcontainer.json .pre-commit-config.yaml
  cd "$REPO"
  run --separate-stderr "$SETUP_DEPENDABOT"
  assert_success
  assert_equal "$(ecosystems .github/dependabot.yml)" "github-actions uv npm cargo docker devcontainers pre-commit"
  # One update-types line per package ecosystem, none for the actions group.
  assert_equal "$(grep -c '^        update-types: \[minor, patch\]$' .github/dependabot.yml)" 6
  run grep -A1 '^      actions:$' .github/dependabot.yml
  assert_output $'      actions:\n        patterns: ["*"]'
}

@test "Python without uv.lock gets pip; a root .devcontainer.json gets devcontainers" {
  new_repo "$REPO" requirements.txt .devcontainer.json
  cd "$REPO"
  run --separate-stderr "$SETUP_DEPENDABOT"
  assert_success
  assert_equal "$(ecosystems .github/dependabot.yml)" "github-actions pip devcontainers"
}

@test "existing config: missing entries appended at its indent, its lines untouched" {
  new_repo "$REPO" pyproject.toml uv.lock
  cd "$REPO"
  mkdir .github
  printf 'version: 2\nupdates:\n    - package-ecosystem: github-actions\n      directory: /\n' >.github/dependabot.yml
  cp .github/dependabot.yml before.yml
  run --separate-stderr "$SETUP_DEPENDABOT"
  assert_success
  assert_output "Extended: .github/dependabot.yml (added uv)"
  run cmp -n "$(wc -c <before.yml)" before.yml .github/dependabot.yml
  assert_success
  run sed -n '5,6p;12,14p' .github/dependabot.yml
  assert_output - <<'EOF'
    - package-ecosystem: uv
      directory: /
        uv:
          patterns: ["*"]
          update-types: [minor, patch]
EOF
}

@test "existing dependabot.yaml with unindented items and no final newline: extended in place" {
  new_repo "$REPO" uv.lock
  cd "$REPO"
  mkdir .github
  printf 'version: 2\nupdates:\n- package-ecosystem: "github-actions"\n  directory: /\n# end' >.github/dependabot.yaml
  run --separate-stderr "$SETUP_DEPENDABOT"
  assert_success
  assert_output "Extended: .github/dependabot.yaml (added uv)"
  [ ! -e .github/dependabot.yml ]
  run sed -n '5,7p' .github/dependabot.yaml
  assert_output - <<'EOF'
# end
- package-ecosystem: uv
  directory: /
EOF
}

@test "existing config without pre-commit: the hook config gets its entry appended, not exit 5" {
  new_repo "$REPO" .pre-commit-config.yaml
  cd "$REPO"
  mkdir .github
  printf 'version: 2\nupdates:\n  - package-ecosystem: github-actions\n    directory: /\n' >.github/dependabot.yml
  run --separate-stderr "$SETUP_DEPENDABOT"
  assert_success
  assert_output "Extended: .github/dependabot.yml (added pre-commit)"
  assert_equal "$(ecosystems .github/dependabot.yml)" "github-actions pre-commit"
}

@test "existing config with an entry for every ecosystem found: exit 5, file untouched" {
  new_repo "$REPO" Dockerfile
  cd "$REPO"
  mkdir .github
  printf 'version: 2\nupdates:\n  - package-ecosystem: "docker"\n    directory: /app\n  - package-ecosystem: github-actions\n    directory: /\n' >.github/dependabot.yml
  cp .github/dependabot.yml before.yml
  run --separate-stderr "$SETUP_DEPENDABOT"
  assert_failure 5
  assert_stderr --partial "Nothing to add: .github/dependabot.yml"
  run cmp before.yml .github/dependabot.yml
  assert_success
}

@test "existing config where updates: is not the last top-level key: exit 4, entries printed, file untouched" {
  new_repo "$REPO" Cargo.toml
  cd "$REPO"
  mkdir .github
  printf 'version: 2\nupdates:\n  - package-ecosystem: github-actions\n    directory: /\nregistries: {}\n' >.github/dependabot.yml
  cp .github/dependabot.yml before.yml
  run --separate-stderr "$SETUP_DEPENDABOT"
  assert_failure 4
  assert_stderr --partial "Nothing written"
  assert_line --index 0 "  - package-ecosystem: cargo"
  run cmp before.yml .github/dependabot.yml
  assert_success
}

@test "outside a Git repo exits 3; an unknown argument exits 2" {
  mkdir "${BATS_TEST_TMPDIR}/no-git-here"
  cd "${BATS_TEST_TMPDIR}/no-git-here"
  run --separate-stderr "$SETUP_DEPENDABOT"
  assert_failure 3
  [ ! -e .github ]
  run --separate-stderr "$SETUP_DEPENDABOT" --force
  assert_failure 2
  assert_stderr --partial "Unknown argument: --force"
}
