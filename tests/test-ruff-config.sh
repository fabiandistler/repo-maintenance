#!/usr/bin/env bash
# A user's lint configuration must not change the repository's baseline (#60).

set -euo pipefail

usage() {
  cat <<'EOF'
Usage: bash tests/test-ruff-config.sh --ruff PATH
Checks that user Ruff settings cannot change this repository's lint results
and that the repository retains Ruff's default rules. Runs offline.
Flags:
  --ruff PATH  Ruff executable (use the baseline's pinned version)
  --help       Show this help
Exit codes: 0 passed, 1 regression, 2 usage error, 3 missing or failing tool
Examples:
  bash tests/test-ruff-config.sh --ruff ruff
  bash /path/to/repo/tests/test-ruff-config.sh --ruff /path/to/pinned/ruff
EOF
}

if [[ $# -eq 1 && $1 == --help ]]; then
  usage
  exit 0
fi
if [[ $# -ne 2 || $1 != --ruff || -z $2 ]]; then
  echo 'Expected --ruff PATH (an executable); see --help.' >&2
  exit 2
fi
ruff_binary="$(command -v "$2")" || {
  echo '--ruff PATH must name an available executable.' >&2
  exit 3
}
if [[ $ruff_binary != /* ]]; then
  ruff_binary="$PWD/$ruff_binary"
fi
repository_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fixture_root="$(mktemp -d)"
trap 'rm -rf "$fixture_root"' EXIT
mkdir -p "$fixture_root/clean" "$fixture_root/strict/ruff"
printf '[lint]\nextend-select = ["D"]\n' >"$fixture_root/strict/ruff/ruff.toml"
cd "$repository_root"

for configuration in clean strict; do
  status=0
  XDG_CONFIG_HOME="$fixture_root/$configuration" "$ruff_binary" check \
    --no-cache --output-format json . >"$fixture_root/$configuration.json" || status=$?
  if [[ $status -gt 1 ]]; then
    echo 'Ruff could not evaluate the repository.' >&2
    exit 3
  fi
  printf '%s\n' "$status" >"$fixture_root/$configuration.status"
done

if ! cmp -s "$fixture_root/clean.status" "$fixture_root/strict.status" ||
  ! cmp -s "$fixture_root/clean.json" "$fixture_root/strict.json"; then
  echo 'FAIL: user Ruff settings changed repository lint results.' >&2
  exit 1
fi

status=0
"$ruff_binary" check --isolated --no-cache --output-format json . \
  >"$fixture_root/default.json" || status=$?
if [[ $status -gt 1 ]]; then
  echo 'Ruff could not evaluate its default rules.' >&2
  exit 3
fi
printf '%s\n' "$status" >"$fixture_root/default.status"
if ! cmp -s "$fixture_root/clean.status" "$fixture_root/default.status" ||
  ! cmp -s "$fixture_root/clean.json" "$fixture_root/default.json"; then
  echo 'FAIL: repository lint results differ from Ruff defaults.' >&2
  exit 1
fi
echo 'PASS: user Ruff settings are isolated and default lint results are preserved.'
