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
# compat base; --builtin / --compat force one of them (#47).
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
FORCE=0
INSTALL=1
BUILTIN=0
COMPAT=0

usage() {
  cat <<'EOF'
Usage: setup-hooks.sh [--builtin|--compat] [--force] [--no-install]
Assembles .pre-commit-config.yaml from fragments/ for the detected project
type (Python, R and/or Shell) plus gitleaks, then runs
`prek update --cooldown-days 7` and `prek install`. Run from anywhere inside
the target Git repo. The base is auto-selected: pure R repos (R detected,
no Python) get the prek-only builtin base, everything else the compat base.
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
  3  environment: fragments missing, not a Git repo, or prek not on PATH
  4  .pre-commit-config.yaml or prek.toml already exists (use --force)
  5  neither Python, R nor shell detected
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
[[ -n "$(git ls-files -- '*.sh' '*.bash' | head -n1)" ]] && has_shell=1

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

{
  echo "# Generated by setup-hooks.sh on $(date +%F). Runner: prek."
  echo "# Update revs with 'prek update --cooldown-days 7'."
  cat "${FRAGMENTS}/${BASE}"
  [[ $has_python -eq 1 ]] && cat "${FRAGMENTS}/python.yaml"
  [[ $has_r -eq 1 ]] && cat "${FRAGMENTS}/r.yaml"
  [[ $has_shell -eq 1 ]] && cat "${FRAGMENTS}/shell.yaml"
  cat "${FRAGMENTS}/secrets.yaml"
} >"$CONFIG"

echo "Written: ${ROOT}/${CONFIG} (python=${has_python}, r=${has_r}, shell=${has_shell}, base=${BASE} ${base_note})"

if ! prek update --cooldown-days 7; then
  echo "WARNING: 'prek update' failed; revs stay at the fragment pins" >&2
  echo "         and may be outdated." >&2
fi

if [[ $INSTALL -eq 0 ]]; then
  echo "Hooks not installed (--no-install). Install later with: prek install"
  [[ $has_r -eq 1 ]] && echo "  plus --hook-type pre-commit --hook-type pre-push in R repos"
  exit 0
fi

# lintr runs on pre-push; without --hook-type, prek install only creates the
# pre-commit hook, and lintr would never fire.
if [[ $has_r -eq 1 ]]; then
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
