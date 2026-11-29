#!/usr/bin/env bash
# Fixture for the issue-195 full maintenance-run case: a clean git repo on main,
# a local bare origin, the catalog template and the scanner. No run records, so
# every job is due and deps-audit wins on catalog order.
set -euo pipefail

case_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
plugin_dir="$(cd "$case_dir/../.." && pwd)"

git init -q -b main .
git config user.name "Eval Fixture"
git config user.email "eval@example.invalid"

mkdir -p scripts maintenance/runs
cp "$plugin_dir/assets/MAINTENANCE.template.md" MAINTENANCE.md
cp "$plugin_dir/assets/maintenance-scan.sh" scripts/maintenance-scan.sh
chmod +x scripts/maintenance-scan.sh

git add -A
git commit -qm "Fixture: catalog, scanner, clean tree"

git init -q --bare "$TMPDIR/origin.git"
git -C "$TMPDIR/origin.git" symbolic-ref HEAD refs/heads/main
git remote add origin "$TMPDIR/origin.git"
git push -q -u origin main
