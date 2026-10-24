#!/usr/bin/env bash
# A conflicting TOML config must not shadow the YAML generated with --force.

set -euo pipefail

repository_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
setup="${repository_root}/plugins/repo-maintenance/skills/prek-hooks/references/setup-hooks.sh"
fixture_root="$(mktemp -d)"
trap 'rm -rf "$fixture_root"' EXIT
mkdir -p "$fixture_root/bin"

# Keep this regression offline while checking what both prek commands see.
cat >"$fixture_root/bin/prek" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ ! -e prek.toml && -s .pre-commit-config.yaml ]] || exit 1
printf '%s\n' "$1" >>prek-calls
EOF
chmod +x "$fixture_root/bin/prek"
export PATH="$fixture_root/bin:$PATH"

for mode in install no-install; do
  target="$fixture_root/$mode"
  mkdir -p "$target"
  git -C "$target" init -q
  printf '[project]\nname = "probe"\n' >"$target/pyproject.toml"
  printf 'repos = []\n' >"$target/prek.toml"
  cp "$target/prek.toml" "$fixture_root/original.toml"
  status=0
  (cd "$target" && "$setup" --no-install) >"$fixture_root/setup.log" 2>&1 || status=$?
  [[ $status -eq 4 ]]
  cmp "$target/prek.toml" "$fixture_root/original.toml"
  [[ ! -e "$target/.pre-commit-config.yaml" && ! -e "$target/prek-calls" ]]

  flags=(--force)
  if [[ $mode == no-install ]]; then
    flags+=(--no-install)
  else
    printf 'repos: []\n' >"$target/.pre-commit-config.yaml"
  fi
  (cd "$target" && "$setup" "${flags[@]}") >"$fixture_root/setup.log" 2>&1
  [[ ! -e "$target/prek.toml" ]]
  grep -q 'id: ruff-check' "$target/.pre-commit-config.yaml"
  printf 'update\n' >"$fixture_root/expected-calls"
  if [[ $mode == install ]]; then
    printf 'install\n' >>"$fixture_root/expected-calls"
  fi
  cmp "$target/prek-calls" "$fixture_root/expected-calls"
done

# An unsupported project must retain its existing config, even with --force.
target="$fixture_root/unsupported"
mkdir -p "$target"
git -C "$target" init -q
cp "$fixture_root/original.toml" "$target/prek.toml"
status=0
(cd "$target" && "$setup" --force --no-install) >"$fixture_root/setup.log" 2>&1 || status=$?
[[ $status -eq 5 ]]
cmp "$target/prek.toml" "$fixture_root/original.toml"
[[ ! -e "$target/.pre-commit-config.yaml" && ! -e "$target/prek-calls" ]]

# A failed replacement write must leave the active TOML available for recovery.
printf '[project]\nname = "probe"\n' >"$target/pyproject.toml"
mkdir "$target/.pre-commit-config.yaml"
status=0
(cd "$target" && "$setup" --force --no-install) >"$fixture_root/setup.log" 2>&1 || status=$?
[[ $status -ne 0 ]]
cmp "$target/prek.toml" "$fixture_root/original.toml"
[[ ! -e "$target/prek-calls" ]]
echo 'PASS: --force replaces conflicting TOML and prek uses the generated YAML.'
