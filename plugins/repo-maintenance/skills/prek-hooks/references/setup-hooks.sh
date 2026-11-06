#!/usr/bin/env bash
# setup-hooks.sh - sets up prek hooks in a repo (Python, R and/or shell).
#
# Invocation, flags and exit codes: usage() below, or --help.
#
# Origin: forge pass 2026-09-09, source material https://prek.j178.dev/
# Decisions: air instead of styler (formatting without an R runtime), jarl on
# commit, lintr on pre-push (needs system R), ruff + ty on the Python side,
# the shellcheck-py and scop/shfmt hooks on the shell side (no Docker),
# gitleaks for every project type. jarl added 2026-10-01 (forge pass, source
# material https://jarl.etiennebacher.com/howto/precommit). Moved from
# fabiandistler/agents into the repo-maintenance plugin 2026-10-12 (#22).
# The base is selected by this script, not by the caller: pure R repos (R
# detected, no Python) get the prek-only builtin base, everything else the
# compat base; --builtin / --compat force one of them (#47). The R lint scope
# is the committed .lintr; R repos without one get the default written (#49).
# Script-created files get .Rbuildignore entries, generated R files a top-level exclude (#45).
# Shell repos get Bats on pre-push, run from submodules vendored under
# test/bats/ at the commits pinned in fragments/bats.yaml (#73).
# Every repo gets the check-file-tokens hook: staged text files over 5000
# tokens (bytes / 4) fail with split instructions; the script is copied into
# scripts/hooks/ because a local hook runs from the target repo.
#
# Closed loop:
#   Measure:   Does .git/hooks/pre-commit exist in the repos, and does prek
#              report real findings on commit ("files were modified by this hook")?
#   Latency:   immediate, on every commit.
#   Criterion: active in >=2 repos after 4 weeks, at least 1 real finding.
#   Adjust:    no finding -> trim the hook set. Script never used a second
#              time -> downgrade to plain templates. jarl finds nothing lintr
#              does not also find -> remove jarl again.
#   Review:    2026-10-21 (Todoist 6hg5rRMj8fX3qc28, incl. jarl)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRAGMENTS="${SCRIPT_DIR}/fragments"
TOKEN_HOOK="scripts/hooks/check-file-tokens.sh"
FORCE=0
INSTALL=1
BUILTIN=0
COMPAT=0

usage() {
  cat <<'EOF'
Usage: setup-hooks.sh [--builtin|--compat] [--force] [--no-install]
Assembles .pre-commit-config.yaml from fragments/ for the detected project
type (Python, R and/or Shell) plus gitleaks and the 5000-token file limit
(check-file-tokens.sh, copied to scripts/hooks/ and staged), then runs
`prek update --cooldown-days 7` and `prek install`. Run from anywhere inside
the target Git repo. The base is auto-selected: pure R repos (R detected,
no Python) get the prek-only builtin base, everything else the compat base.
Shell repos also get a Bats pre-push hook; the bats-core, bats-assert and
bats-support submodules are added under test/bats/ (network) unless present,
and test/smoke.bats is written when the repo has no test/*.bats yet.
  --builtin     force the prek-only builtin base (no clone, no Python env)
  --compat      force the compat base, which also runs under pre-commit
  --force       overwrite an existing .pre-commit-config.yaml / prek.toml
  --no-install  write and pin the config only; skip `prek install`
  -h, --help    this text
Examples:
  setup-hooks.sh
  setup-hooks.sh --force
  setup-hooks.sh --builtin --force
Exit codes:
  0  config written (and hooks installed unless --no-install)
  2  unknown argument, or --builtin together with --compat
  3  environment: fragments missing, not a Git repo, prek not on PATH,
     or a Bats submodule could not be added
  4  .pre-commit-config.yaml or prek.toml already exists (use --force)
  5  neither Python, R nor shell detected
Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md
(repo fabiandistler/repo-maintenance).
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --builtin)
      BUILTIN=1
      shift
      ;;
    --compat)
      COMPAT=1
      shift
      ;;
    --force)
      FORCE=1
      shift
      ;;
    --no-install)
      INSTALL=0
      shift
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1 (see --help)" >&2
      exit 2
      ;;
  esac
done

[[ -d "$FRAGMENTS" ]] || {
  echo "Fragments not found: $FRAGMENTS" >&2
  exit 3
}

if [[ $BUILTIN -eq 1 && $COMPAT -eq 1 ]]; then
  echo "Use either --builtin or --compat, not both." >&2
  exit 2
fi

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "Not a Git repository." >&2
  exit 3
}
cd "$ROOT"

command -v prek >/dev/null 2>&1 || {
  echo "prek not on PATH. Install e.g.: uv tool install prek" >&2
  exit 3
}

CONFIG=".pre-commit-config.yaml"
if [[ -e "$CONFIG" && $FORCE -eq 0 ]]; then
  echo "$CONFIG already exists. Overwrite with --force." >&2
  exit 4
fi
if [[ -e "prek.toml" && $FORCE -eq 0 ]]; then
  echo "prek.toml already exists; prek would ignore the YAML. Overwrite with --force." >&2
  exit 4
fi

has_python=0
has_r=0
has_shell=0
[[ -f pyproject.toml || -f setup.py ]] && has_python=1
[[ -n "$(git ls-files -- '*.py' | head -n1)" ]] && has_python=1
[[ -f DESCRIPTION ]] && has_r=1
[[ -n "$(git ls-files -- '*.R' '*.r' | head -n1)" ]] && has_r=1
# The token hook this script copies in is not the repo's own shell code.
[[ -n "$(git ls-files -- '*.sh' '*.bash' ":(exclude)${TOKEN_HOOK}" | head -n1)" ]] && has_shell=1

if [[ $has_python -eq 0 && $has_r -eq 0 && $has_shell -eq 0 ]]; then
  echo "Neither Python, R nor shell files found. Nothing to set up." >&2
  exit 5
fi

# The base is this script's decision, not the caller's: in a pure R repo (R
# detected, no Python) the compat clone would create a Python venv that serves
# only the whitespace hooks, so the prek-only builtin base is auto-selected;
# everything else keeps the compat base. Both flags force their base, so a
# caller can always opt out of the auto-selection.
if [[ $BUILTIN -eq 1 ]]; then
  BASE="base-builtin.yaml"
  base_note="(forced --builtin)"
elif [[ $COMPAT -eq 1 ]]; then
  BASE="base-compat.yaml"
  base_note="(forced --compat)"
elif [[ $has_r -eq 1 && $has_python -eq 0 ]]; then
  BASE="base-builtin.yaml"
  base_note="(auto-selected: pure R repo)"
else
  BASE="base-compat.yaml"
  base_note="(auto-selected: not pure R)"
fi

if [[ $has_r -eq 1 ]] && ! command -v Rscript >/dev/null 2>&1; then
  echo "WARNING: Rscript missing; the lintr pre-push hook will fail at run time." >&2
fi

# ruff >= 0.16 enables 413 default rules instead of 59, so the first run
# reports many findings. extend-select keeps that default; it adds rules.
if [[ $has_python -eq 1 && ! -e ruff.toml && ! -e .ruff.toml ]] &&
  ! grep -qs '^\[tool\.ruff' pyproject.toml; then
  echo "WARNING: no ruff config found; ruff >= 0.16 enables 413 rules by default," >&2
  echo "         so expect many findings on the first prek run --all-files." >&2
  echo "         Clear them with ruff check --fix, then ruff check --add-noqa." >&2
  echo '         Add rules with [tool.ruff.lint] extend-select = ["S"]; never select.' >&2
fi

# A formatter that runs in CI (styler auto-commits its output, a Makefile
# target or a DESCRIPTION Suggests entry calls black) fights the installed
# hooks: CI reformats every push, the air/ruff-format hook reverts it on the
# next commit (#46). Word boundaries keep near-matches like `blackboost`
# from matching. Warn and keep going; the exit code stays 0.
ci_formatter_patterns='\b(styler|style_pkg|black|autopep8|yapf)\b'
ci_formatter_file=""
for workflow in .github/workflows/*.yml .github/workflows/*.yaml; do
  if [[ -f "$workflow" ]] && grep -qsE "$ci_formatter_patterns" "$workflow"; then
    ci_formatter_file="$workflow"
    break
  fi
done
if [[ -z "$ci_formatter_file" && -f Makefile ]] &&
  grep -qsE "$ci_formatter_patterns" Makefile; then
  ci_formatter_file="Makefile"
fi
if [[ -z "$ci_formatter_file" && -f DESCRIPTION ]] &&
  # R formatters live in Suggests; grep that field block only, spanning its
  # indented continuation lines, so free text elsewhere stays silent.
  awk '/^Suggests:/{s=1; next} s && /^[^[:space:]]/{exit} s' DESCRIPTION |
  grep -qsE "$ci_formatter_patterns"; then
  ci_formatter_file="DESCRIPTION"
fi
if [[ -n "$ci_formatter_file" ]]; then
  echo "WARNING: $ci_formatter_file runs a formatter that the installed" >&2
  echo "         hooks also provide (styler, style_pkg, black, autopep8, yapf);" >&2
  echo "         CI reformats every push and the air/ruff-format hook reverts it." >&2
  echo "         Either replace the CI formatter with a read-only check of the" >&2
  echo "         hook formatter, or keep it and drop the hook formatter:" >&2
  echo "         the CI-formatter step of this skill covers both ways." >&2
fi

# The R lint scope lives in a committed .lintr: the gates and the lintr hook
# all call bare lintr::lint_package() and read it (#49). Write the default only
# when the repo has none - a `.lintr` or the experimental `.lintr.R` counts as
# an existing config and is never touched, with or without --force.
lintr_state=""
if [[ $has_r -eq 1 ]]; then
  if [[ -e .lintr || -e .lintr.R ]]; then
    lintr_state=existing
  else
    cat >.lintr <<'EOF'
linters: linters_with_defaults(
    object_usage_linter(),
    unused_import_linter(),
    brace_linter = NULL # air allows { on its own line after an infix (e.g. %dopar%); brace_linter disagrees
  )
EOF
    lintr_state=default
  fi
fi

# R CMD build ships top-level files and R CMD check flags them as a NOTE, and
# a new NOTE makes the next diff against the recorded baseline look like a
# regression (fmisc#70/#71 had to add these by hand). Usethis-style anchored
# patterns, appended per line only when missing so reruns stay idempotent;
# the .lintr entry only when the script found or wrote a .lintr, not when
# `.lintr.R` is the repo's config (#45).
if [[ -f DESCRIPTION ]]; then
  rbuildignore_patterns=('^\.pre-commit-config\.yaml$' '^scripts/hooks$')
  if [[ -e .lintr ]]; then
    rbuildignore_patterns+=('^\.lintr$')
  fi
  for rbuildignore_pattern in "${rbuildignore_patterns[@]}"; do
    if ! grep -qxF -- "$rbuildignore_pattern" .Rbuildignore 2>/dev/null; then
      if [[ -f .Rbuildignore ]] && [[ -n "$(tail -c1 .Rbuildignore)" ]]; then
        printf '\n' >>.Rbuildignore
      fi
      printf '%s\n' "$rbuildignore_pattern" >>.Rbuildignore
    fi
  done
fi

# The Bats hook runs the vendored bats-core, so a shell repo needs the
# submodules before the hook can work. The pins live in fragments/bats.yaml
# (one `# bats-submodule: <name> <tag> <commit>` line each), the single
# source; the generated config carries the same lines as comments. An existing
# path is the repo's own pin and is kept, with or without --force (#73).
if [[ $has_shell -eq 1 ]]; then
  bats_pins=()
  while IFS= read -r bats_pin; do
    bats_pins+=("$bats_pin")
  done < <(grep '^  # bats-submodule: ' "${FRAGMENTS}/bats.yaml")
  if [[ ${#bats_pins[@]} -eq 0 ]]; then
    echo "No '# bats-submodule:' pin lines in ${FRAGMENTS}/bats.yaml." >&2
    exit 3
  fi
  for bats_pin in "${bats_pins[@]}"; do
    read -r _ _ bats_name bats_tag bats_commit <<<"$bats_pin"
    bats_path="test/bats/${bats_name}"
    if [[ -e "$bats_path" ]]; then
      echo "Kept existing ${bats_path}"
      continue
    fi
    if ! git submodule add -q "https://github.com/bats-core/${bats_name}" "$bats_path" ||
      ! git -C "$bats_path" checkout -q "$bats_commit" ||
      ! git add -- "$bats_path"; then
      echo "Could not add Bats submodule ${bats_path} at ${bats_tag}." >&2
      exit 3
    fi
    echo "Added Bats submodule ${bats_path} at ${bats_tag}"
  done
fi

# Without a test/*.bats the pre-push hook fails with "Found no tests", so a
# shell repo gets a first test that keeps it green: a --help smoke test for
# the first committed, executable shell script whose case statement handles
# --help and that carries no `bats-exempt:` marker, else a skipped
# placeholder whose TODO names the rule. Never touches existing tests, so
# reruns leave test/ alone (#73).
if [[ $has_shell -eq 1 ]]; then
  if compgen -G 'test/*.bats' >/dev/null; then
    echo "Kept existing Bats tests in test/"
  else
    bats_smoke_script=""
    while read -r bats_mode _ _ bats_candidate; do
      if [[ $bats_mode == 100755 && $bats_candidate != test/* ]] &&
        grep -qE -- '--help[[:space:]]*\)' "$bats_candidate" &&
        ! grep -q 'bats-exempt:' "$bats_candidate"; then
        bats_smoke_script="$bats_candidate"
        break
      fi
    done < <(git ls-files -s -- '*.sh' '*.bash')
    mkdir -p test
    bats_first_test="test/smoke.bats"
    if [[ -n "$bats_smoke_script" ]]; then
      cat >"$bats_first_test" <<EOF
#!/usr/bin/env bats
# First test, written by setup-hooks.sh: a --help smoke test. Committed,
# executable shell scripts need Bats tests (templates, hooks and vendored
# copies are exempt, marked with a \`# bats-exempt: <reason>\` comment that
# for a vendored copy names its upstream tests); extend this file.

setup() {
  load bats/bats-support/load
  load bats/bats-assert/load
}

@test "${bats_smoke_script} --help exits 0" {
  run "\${BATS_TEST_DIRNAME}/../${bats_smoke_script}" --help
  assert_success
}
EOF
      echo "Wrote ${bats_first_test}: --help smoke test for ${bats_smoke_script}"
    else
      cat >"$bats_first_test" <<'EOF'
#!/usr/bin/env bats
# Placeholder, written by setup-hooks.sh because no committed, executable
# shell script with a --help case was found.
# TODO: committed, executable shell scripts need Bats tests (templates,
# hooks and vendored copies are exempt, marked with a `# bats-exempt: <reason>`
# comment that for a vendored copy names its upstream tests). Replace this
# placeholder with real tests.

@test "placeholder: replace with tests for this repo's executable scripts" {
  skip "TODO: write Bats tests for the committed, executable scripts"
}
EOF
      echo "Wrote ${bats_first_test}: placeholder, replace it with real tests"
    fi
    git add -- "$bats_first_test"
  fi
fi

# The token hook is `repo: local`, so its script must live in the target
# repo. Shell detection excludes the copy (a --force rerun finds it staged)
# and the smoke-test pick skips it by its bats-exempt marker. The plugin owns
# the copy, so every run that writes the config refreshes it.
mkdir -p "$(dirname "$TOKEN_HOOK")"
cp -- "${SCRIPT_DIR}/check-file-tokens.sh" "$TOKEN_HOOK"
# --chmod=+x: with core.fileMode=false (WSL on /mnt/c, Windows) git add would
# record 100644, and the base's check-shebang-scripts-are-executable reads
# the mode from the index (#93).
git add --chmod=+x -- "$TOKEN_HOOK"

{
  echo "# Generated by setup-hooks.sh on $(date +%F). Runner: prek."
  echo "# Update revs with 'prek update --cooldown-days 7'."
  # Emitted as a top-level key next to repos:, not inside a fragment: the
  # fragments are the list body under repos:, an exclude there would not work.
  if [[ $has_r -eq 1 ]]; then
    echo "#45: generated files - Rcpp outputs and vignette output - are not reviewable source; hooks linting them would only report artifacts."
    echo "exclude: '^(R/RcppExports\.R|R/cpp11\.R|doc/|docs/)'"
  fi
  cat "${FRAGMENTS}/${BASE}"
  cat "${FRAGMENTS}/file-tokens.yaml"
  [[ $has_python -eq 1 ]] && cat "${FRAGMENTS}/python.yaml"
  [[ $has_r -eq 1 ]] && cat "${FRAGMENTS}/r.yaml"
  if [[ $has_shell -eq 1 ]]; then
    cat "${FRAGMENTS}/shell.yaml"
    cat "${FRAGMENTS}/bats.yaml"
  fi
  cat "${FRAGMENTS}/secrets.yaml"
} >"$CONFIG"

# prek prefers TOML over YAML, so --force must remove the superseded config
# after its replacement has been written successfully.
if [[ $FORCE -eq 1 && -e prek.toml ]]; then
  rm -- prek.toml
fi

lintr_field=""
[[ $has_r -eq 1 ]] && lintr_field=", lintr-config=${lintr_state}"
echo "Written: ${ROOT}/${CONFIG} (python=${has_python}, r=${has_r}, shell=${has_shell}, base=${BASE} ${base_note}${lintr_field})"

if ! prek update --cooldown-days 7; then
  echo "WARNING: 'prek update' failed; revs stay at the fragment pins" >&2
  echo "         and may be outdated." >&2
fi

if [[ $INSTALL -eq 0 ]]; then
  echo "Hooks not installed (--no-install). Install later with: prek install"
  if [[ $has_r -eq 1 || $has_shell -eq 1 ]]; then
    echo "  plus --hook-type pre-commit --hook-type pre-push in R and shell repos"
  fi
  exit 0
fi

# lintr and bats run on pre-push; without --hook-type, prek install only
# creates the pre-commit hook, and neither would ever fire.
if [[ $has_r -eq 1 || $has_shell -eq 1 ]]; then
  prek install --hook-type pre-commit --hook-type pre-push
else
  prek install
fi

cat <<'EOF'

Next step, deliberately not run automatically:

  prek run --all-files

The first run reformats the whole repo and produces a large diff.
Commit it on its own, not together with the next feature change.
EOF
