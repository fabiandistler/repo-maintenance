#!/usr/bin/env bats
# fix-artipacked.sh: where it writes persist-credentials: false (a step with no
# with:, a step with one, a name: before uses:), which checkouts it keeps (a
# later step that pushes, an explicit value, a flow-style with:), that the
# pkgdown deploy action does not count as a push, the rerun, and the exit
# codes 2, 3 and 5. Needs git only.

setup() {
  load test_helper
  FIX_ARTIPACKED="${REPO_ROOT}/plugins/repo-maintenance/skills/maintenance-run/references/fix-artipacked.sh"
  REPO="${BATS_TEST_TMPDIR}/repo"
  new_repo "$REPO"
  mkdir -p "${REPO}/.github/workflows"
  cd "$REPO" || return
}

@test "--help lists the exit codes and points to the plugin-wide table" {
  [ -x "$FIX_ARTIPACKED" ]
  run --separate-stderr "$FIX_ARTIPACKED" --help
  assert_success
  assert_line "  5  no checkout to change (none found, all set, or all kept)"
  assert_output --partial 'Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md'
}

@test "unknown argument exits 2" {
  run --separate-stderr "$FIX_ARTIPACKED" --force
  assert_failure 2
}

@test "outside a Git repository exits 3" {
  cd "$BATS_TEST_TMPDIR" || return
  run --separate-stderr "$FIX_ARTIPACKED"
  assert_failure 3
}

@test "no workflows exits 5" {
  rmdir .github/workflows
  run --separate-stderr "$FIX_ARTIPACKED"
  assert_failure 5
}

@test "a checkout without with: gets one; one with with: gets a line at its children's indent" {
  cat >.github/workflows/ci.yml <<'EOF'
on: push
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@0123456789abcdef0123456789abcdef01234567 # v4.4.0
      - run: make test
  lint:
    runs-on: ubuntu-latest
    steps:
      - name: Check out
        uses: "actions/checkout@v4"
        with:
            fetch-depth: 0
            submodules: true

      - run: make lint
EOF
  run --separate-stderr "$FIX_ARTIPACKED"
  assert_success
  assert_output - <<'EOF'
Fixed: .github/workflows/ci.yml:6 (job check)
Fixed: .github/workflows/ci.yml:12 (job lint)
EOF
  run diff -u - .github/workflows/ci.yml <<'EOF'
on: push
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@0123456789abcdef0123456789abcdef01234567 # v4.4.0
        with:
          persist-credentials: false
      - run: make test
  lint:
    runs-on: ubuntu-latest
    steps:
      - name: Check out
        uses: "actions/checkout@v4"
        with:
            fetch-depth: 0
            submodules: true
            persist-credentials: false

      - run: make lint
EOF
  assert_success
}

@test "each workflow file is fixed and reported, .yml before .yaml" {
  printf 'jobs:\n  a:\n    steps:\n      - uses: actions/checkout@v4\n' >.github/workflows/b.yml
  printf 'jobs:\n  b:\n    steps:\n      - uses: actions/checkout@v4\n' >.github/workflows/a.yaml
  run --separate-stderr "$FIX_ARTIPACKED"
  assert_success
  assert_output - <<'EOF'
Fixed: .github/workflows/b.yml:4 (job a)
Fixed: .github/workflows/a.yaml:4 (job b)
EOF
  run grep -c 'persist-credentials: false' .github/workflows/b.yml .github/workflows/a.yaml
  assert_output - <<'EOF'
.github/workflows/b.yml:1
.github/workflows/a.yaml:1
EOF
}

@test "a job that pushes later keeps its checkout; the other job in the file is fixed" {
  cat >.github/workflows/docs.yaml <<'EOF'
on: push
jobs:
  docs:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: |
          git commit -am "docs"
          git push
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
EOF
  run --separate-stderr "$FIX_ARTIPACKED"
  assert_success
  assert_output - <<'EOF'
Kept: .github/workflows/docs.yaml:6 (job docs): a later step runs a git command that talks to the remote
Fixed: .github/workflows/docs.yaml:13 (job test)
EOF
  run sed -n 6,7p .github/workflows/docs.yaml
  assert_output - <<'EOF'
      - uses: actions/checkout@v4
      - run: |
EOF
}

@test "a push before the checkout does not count; the commit action and deploy_to_branch do" {
  cat >.github/workflows/ci.yml <<'EOF'
jobs:
  early:
    steps:
      - run: git push origin HEAD
      - uses: actions/checkout@v4
  autocommit:
    steps:
      - uses: actions/checkout@v4
      - uses: stefanzweifel/git-auto-commit-action@v5
  pkgdown:
    steps:
      - uses: actions/checkout@v4
      - run: Rscript -e 'pkgdown::deploy_to_branch(new_process = FALSE)'
EOF
  run --separate-stderr "$FIX_ARTIPACKED"
  assert_success
  assert_output - <<'EOF'
Fixed: .github/workflows/ci.yml:5 (job early)
Kept: .github/workflows/ci.yml:8 (job autocommit): a later step uses an action that pushes with the checkout credentials
Kept: .github/workflows/ci.yml:12 (job pkgdown): a later step runs pkgdown::deploy_to_branch, which pushes with git
EOF
}

@test "the r-lib pkgdown template is fixed: its deploy action pushes with its own token" {
  cat >.github/workflows/pkgdown.yaml <<'EOF'
jobs:
  pkgdown:
    permissions:
      contents: write
    steps:
      - uses: actions/checkout@v4
      - run: pkgdown::build_site_github_pages(new_process = FALSE, install = FALSE)
        shell: Rscript {0}
      - name: Deploy to GitHub pages
        uses: JamesIves/github-pages-deploy-action@v4.5.0
        with:
          clean: false
          branch: gh-pages
          folder: docs
EOF
  run --separate-stderr "$FIX_ARTIPACKED"
  assert_success
  assert_output "Fixed: .github/workflows/pkgdown.yaml:6 (job pkgdown)"
}

@test "an explicit value and a flow-style with: are kept; a false one is left alone" {
  cat >.github/workflows/ci.yml <<'EOF'
jobs:
  explicit:
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: ${{ inputs.persist }}
  flow:
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
  done:
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
EOF
  cp .github/workflows/ci.yml "${BATS_TEST_TMPDIR}/before.yml"
  run --separate-stderr "$FIX_ARTIPACKED"
  assert_failure 5
  assert_output - <<'EOF'
Kept: .github/workflows/ci.yml:4 (job explicit): persist-credentials is set to ${{ inputs.persist }}
Kept: .github/workflows/ci.yml:9 (job flow): with: is a flow mapping; add persist-credentials: false by hand
EOF
  run cmp .github/workflows/ci.yml "${BATS_TEST_TMPDIR}/before.yml"
  assert_success
}

@test "a rerun changes nothing and exits 5; other actions and keys stay untouched" {
  cat >.github/workflows/ci.yml <<'EOF'
jobs:
  check:
    steps:
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - uses: actions/checkout@v4
    env:
      CI: true
EOF
  run --separate-stderr "$FIX_ARTIPACKED"
  assert_success
  assert_output "Fixed: .github/workflows/ci.yml:7 (job check)"
  cp .github/workflows/ci.yml "${BATS_TEST_TMPDIR}/fixed.yml"
  run --separate-stderr "$FIX_ARTIPACKED"
  assert_failure 5
  assert_output ""
  run diff -u - .github/workflows/ci.yml <<'EOF'
jobs:
  check:
    steps:
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
    env:
      CI: true
EOF
  assert_success
}
