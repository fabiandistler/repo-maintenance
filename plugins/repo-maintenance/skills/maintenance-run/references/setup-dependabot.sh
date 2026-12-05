#!/usr/bin/env bash
# setup-dependabot.sh - writes .github/dependabot.yml in the bootstrap PR, or
# appends the missing entries to the repo's existing Dependabot config.
#
# The gate pins its actions to commit SHAs (zizmor's unpinned-uses audit), and
# without Dependabot nothing moves those pins. The gate's zizmor also audits
# this file: its dependabot-cooldown audit fails an entry with no cooldown or
# one under 7 days. The hook revs in .pre-commit-config.yaml (gitleaks among
# them) get an entry too: a stale gitleaks rev weakens the secret scan unseen.
# Tests: test/setup-dependabot.bats.
#
# Invocation and exit codes: usage() below, or --help.

set -euo pipefail

usage() {
  cat <<'EOF'
Usage: setup-dependabot.sh
Writes .github/dependabot.yml with one entry per Dependabot ecosystem found at
the repo root: github-actions always; uv (uv.lock), else pip (pyproject.toml
or requirements.txt); npm (package.json); cargo (Cargo.toml); docker
(Dockerfile); devcontainers (.devcontainer.json or
.devcontainer/devcontainer.json); pre-commit (.pre-commit-config.yaml).
R has no Dependabot ecosystem.
Each entry checks weekly with a 7-day cooldown and groups its updates into one
PR. For the package ecosystems the group takes minor and patch updates only,
so a major update arrives as a PR of its own.
An existing .github/dependabot.yml or .github/dependabot.yaml gets only the
missing entries, appended at the end. That needs `updates:` as its last
top-level key, holding a block list; any other shape is left untouched and
the missing entries are printed for adding by hand.
Run from anywhere inside the target Git repo.
  -h, --help  this text
Exit codes:
  0  config written, or the missing entries appended
  2  unknown argument
  3  not a Git repository
  4  existing config in another shape: nothing written, entries printed
  5  the existing config has an entry for every ecosystem found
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

ecosystems=(github-actions)
if [[ -f uv.lock ]]; then
  ecosystems+=(uv)
elif [[ -f pyproject.toml || -f requirements.txt ]]; then
  ecosystems+=(pip)
fi
[[ -f package.json ]] && ecosystems+=(npm)
[[ -f Cargo.toml ]] && ecosystems+=(cargo)
[[ -f Dockerfile ]] && ecosystems+=(docker)
[[ -f .devcontainer.json || -f .devcontainer/devcontainer.json ]] && ecosystems+=(devcontainers)
[[ -f .pre-commit-config.yaml ]] && ecosystems+=(pre-commit)

# updates_item ECOSYSTEM INDENT - one item of the updates: list, its dash INDENT spaces in.
updates_item() {
  local ecosystem="$1" pad group
  pad="$(printf '%*s' "$2" '')"
  group="$ecosystem"
  [[ $ecosystem == github-actions ]] && group=actions
  {
    echo "- package-ecosystem: ${ecosystem}"
    echo "  directory: /"
    echo "  schedule:"
    echo "    interval: weekly"
    echo "  cooldown:"
    echo "    default-days: 7"
    echo "  groups:"
    echo "    ${group}:"
    echo '      patterns: ["*"]'
    if [[ $ecosystem != github-actions ]]; then
      echo "      update-types: [minor, patch]"
    fi
  } | sed "s/^/${pad}/"
}

# updates_item_indent FILE - prints the indent of the first updates: item. Fails
# unless FILE has the one shape the append is tested on: `updates:` is the last
# top-level key and holds a block list.
updates_item_indent() {
  awk '
    function refuse() { refused = 1; exit }
    /^[ \t]*(#.*)?$/ { next }
    /^updates:[ \t]*(#.*)?$/ { if (seen) refuse(); seen = 1; next }
    !seen { next }
    indent == "" { if (!match($0, /^ *- /)) refuse(); indent = RLENGTH - 2; next }
    indent == 0 && /^(- | )/ { next }
    indent > 0 && /^ / { next }
    { refuse() }
    END { if (refused || indent == "") exit 1; print indent }
  ' "$1"
}

config=""
for candidate in .github/dependabot.yml .github/dependabot.yaml; do
  if [[ -f $candidate ]]; then
    config="$candidate"
    break
  fi
done

if [[ -z $config ]]; then
  config=.github/dependabot.yml
  mkdir -p .github
  {
    echo "# Keeps the SHA-pinned actions current (zizmor's unpinned-uses audit blocks tag refs)."
    echo "# zizmor's dependabot-cooldown audit fails a cooldown under 7 days."
    echo "version: 2"
    echo "updates:"
    for ecosystem in "${ecosystems[@]}"; do
      updates_item "$ecosystem" 2
    done
  } >"$config"
  echo "Written: ${config} (${ecosystems[*]})"
  exit 0
fi

# An ecosystem counts as covered when any entry names it, whatever its directory.
covered=" $(sed -nE "s/^[[:space:]]*(-[[:space:]]+)?package-ecosystem:[[:space:]]*[\"']?([a-z-]+).*/\2/p" "$config" | tr '\n' ' ')"
missing=()
for ecosystem in "${ecosystems[@]}"; do
  [[ $covered == *" ${ecosystem} "* ]] || missing+=("$ecosystem")
done
if [[ ${#missing[@]} -eq 0 ]]; then
  echo "Nothing to add: ${config} has an entry for each of: ${ecosystems[*]}" >&2
  exit 5
fi

if ! indent="$(updates_item_indent "$config")"; then
  echo "Refused: ${config} does not end in a block list under updates:. Nothing written;" \
    "add these entries to its updates: list by hand:" >&2
  for ecosystem in "${missing[@]}"; do
    updates_item "$ecosystem" 2
  done
  exit 4
fi

{
  # A last line without a newline would swallow the first appended line.
  [[ -z "$(tail -c 1 "$config")" ]] || echo
  for ecosystem in "${missing[@]}"; do
    updates_item "$ecosystem" "$indent"
  done
} >>"$config"
echo "Extended: ${config} (added ${missing[*]})"
