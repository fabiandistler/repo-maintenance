#!/usr/bin/env python3
"""maintenance-assets - the plugin assets a target repo carries, and their drift.

ASSETS in maintenance_assets/asset_list.py is the one list of what the maintenance-run
bootstrap vendors: each asset's source in the plugin, its target path in the repo, and the
repo facts it applies to (CI system and marker files at the repo root). The repo's
maintenance/assets.lock has one row per copied asset: its path, its source, the plugin
commit it came from, and the SHA-256 of the copy as written. For the CI workflows
(assets/ci/) that hash is pin-normalized: the ref and trailing comment of every
`uses: <action>@<ref>  # vX` are replaced by a placeholder first, because the action pins
belong to the target repo and its Dependabot.

  copy         bootstrap: copy the applicable assets the repo is missing, and lock them
  check        job asset-drift, read-only: each copy against its lock row and the installed
               plugin, the catalog's job table against the template's, and the hook
               config's stanzas against the prek-hooks fragments it was built from
  update       job asset-drift: replace outdated copies, lock unlocked ones
  append-jobs  job asset-drift: append template jobs missing from MAINTENANCE.md

The hash rule: a copy that still matches its lock row while the plugin changed is
`outdated`, the one state in which replacing it loses nothing. A copy that no longer
matches its row was adapted here, and a copy without a row that differs from the plugin
cannot be told apart from one; both are only reported. A difference in pins only is no
difference. Nothing overwrites an existing file except `update` on an outdated copy; for a
workflow it takes the content from the plugin and keeps the repo's pin of every action the
repo already uses, and a workflow that pins one action to two refs is only reported.
No verb writes .pre-commit-config.yaml: a fragment hook it lacks or defines differently is
only reported (maintenance_assets/hook_fragments.py).

A symlink at a target is skipped as "not a copy", and no write goes through a symlinked
directory: if a directory between the repo root and a file to write is a symlink, the verb
refuses before writing anything.

Runs from the plugin, never as a vendored copy: the plugin root is resolved from this
file's location, the target repo from the working directory. The code lives in the
maintenance_assets package next to this file, one module per topic (see its __init__.py).

Exit codes: --help lists the ones this script uses (HELP_EPILOG below).
Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md
(repo fabiandistler/repo-maintenance).

Part of: plugin `repo-maintenance`, skill `maintenance-run` (bootstrap, job asset-drift).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from maintenance_assets.asset_list import (
    ASSETS,
    BY_TARGET,
    CATALOG,
    CI_SYSTEMS,
    PLUGIN_ROOT,
    Asset,
    Repo,
)
from maintenance_assets.catalog import append_jobs, catalog_drift, read_catalog
from maintenance_assets.errors import Refused, RepoProblem
from maintenance_assets.hook_fragments import hook_drift
from maintenance_assets.lock import (
    LOCK,
    PLUGIN_SHA,
    LockRow,
    fingerprint,
    lock_row_for,
    read_lock,
    write_lock,
)
from maintenance_assets.pins import repo_pins, with_repo_pins
from maintenance_assets.safe_write import create_file, overwrite_file, write_refusals

# State of one asset in the target repo -> what it means and what the job does with it.
STATES = {
    "current": "matches its lock row and the plugin",
    "unlocked": "matches the plugin, but its lock row is missing or stale: `update` locks it",
    "outdated": "unchanged since the copy, the plugin changed: `update` replaces it",
    "adapted": "changed here since the copy, and the plugin differs: report",
    "pinned-twice": "outdated, but one action is pinned to two refs here: report",
    "unknown": "differs from the plugin, no lock row: report",
    "deleted": "lock row, but no file: report",
    "absent": "applies to this repo, no file and no lock row: report",
    "symlink": "symlink, not a copy: skipped",
    "retired": "lock row for an asset the plugin no longer ships: report",
}
SAFE = ("outdated", "unlocked")
REPORTED = ("adapted", "pinned-twice", "unknown", "deleted", "absent", "retired")

HELP_EPILOG = """\
CI: github, azure or none. SHA: the plugin's commit, found in a Git checkout or a cache
  directory named after it; required where it is not, e.g. in a synced plugin (no .git).
Examples:
  python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" check --ci github
  python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" update scripts/maintenance-scan.sh
  python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" copy --ci none \\
    --plugin-sha "$(git -C <repo-maintenance checkout> rev-parse HEAD)"
Exit codes: 0 done (check: also with findings), 2 usage, 3 environment (no Git repo,
  MAINTENANCE.md missing, malformed lock or job table), 4 refused (a path that is not
  outdated or unlocked, or a symlinked parent directory); nothing was written
"""


# Exit 2 when the plugin cannot tell its commit and --plugin-sha is missing (#150).
NO_PLUGIN_SHA = """\
--plugin-sha is required here: the plugin cannot tell its own commit, because
{root} is neither a Git checkout that tracks the plugin nor a marketplace cache
directory named after the commit. A synced plugin, such as
/root/.claude/plugins/synced/<id>/repo-maintenance, has no .git. Pass the commit these
plugin files come from, e.g. that of the repo-maintenance checkout used:
  --plugin-sha "$(git -C <checkout> rev-parse HEAD)\""""


def own_commit() -> str | None:
    """The plugin's commit where the plugin can tell it, else None.

    Claude Code names a marketplace cache directory after the commit; a checkout has its
    HEAD. The checkout must track the plugin: a home directory under Git that merely
    contains a synced copy would lend its own HEAD.
    """
    if PLUGIN_SHA.fullmatch(PLUGIN_ROOT.name):
        return PLUGIN_ROOT.name
    git = ["git", "-C", str(PLUGIN_ROOT)]
    in_head = subprocess.run(
        [*git, "cat-file", "-e", "HEAD:./.claude-plugin/plugin.json"],
        capture_output=True,
        check=False,
    )
    if in_head.returncode != 0:
        return None
    head = subprocess.run(
        [*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    )
    return head.stdout.strip()


def repo_root() -> Path:
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RepoProblem("Not inside a Git repository: run from the target repo.")
    return Path(proc.stdout.strip())


def updated_content(root: Path, asset: Asset) -> bytes:
    """What `update` writes for an outdated copy."""
    plugin_content = (PLUGIN_ROOT / asset.source).read_bytes()
    if not asset.pinned:
        return plugin_content
    return with_repo_pins(plugin_content, repo_pins((root / asset.target).read_bytes()))


# --- asset drift -------------------------------------------------------------------------


def asset_state(root: Path, asset: Asset, row: LockRow | None) -> str | None:
    """The asset's state in the repo (a STATES key); None without a file and a lock row."""
    target = root / asset.target
    if target.is_symlink():
        return "symlink"
    if not target.exists():
        return "deleted" if row else None
    content = target.read_bytes()
    local = fingerprint(asset, content)
    if local == fingerprint(asset, (PLUGIN_ROOT / asset.source).read_bytes()):
        return "current" if row and row.sha256 == local else "unlocked"
    if row is None:
        return "unknown"
    if row.sha256 != local:
        return "adapted"
    if asset.pinned and any(len(refs) > 1 for refs in repo_pins(content).values()):
        return "pinned-twice"
    return "outdated"


def asset_drift(repo: Repo, lock: dict[str, LockRow]) -> list[tuple[str, str, str]]:
    """(state, path, source) for every asset with a file, a lock row, or that applies."""
    drift = []
    for asset in ASSETS:
        state = asset_state(repo.root, asset, lock_row_for(lock, asset))
        if state is None and asset.applies(repo):
            state = "absent"
        if state is not None:
            drift.append((state, asset.target, asset.source))
    shipped = {(asset.target, asset.source) for asset in ASSETS}
    drift += [
        ("retired", row.path, row.source)
        for row in lock.values()
        if (row.path, row.source) not in shipped
    ]
    return drift


# --- verbs -------------------------------------------------------------------------------


def copy_assets(repo: Repo, plugin_sha: str, dry_run: bool) -> list[str]:
    """Copy every applicable asset whose target does not exist, and lock the copies."""
    lock = read_lock(repo.root)
    lines = []
    to_copy = []
    for asset in (CATALOG, *ASSETS):
        if not asset.applies(repo):
            continue
        target = repo.root / asset.target
        if target.is_symlink():
            lines.append(f"kept    {asset.target} (symlink, not a copy: skipped)")
        elif target.exists():
            lines.append(f"kept    {asset.target} (exists, not overwritten)")
        else:
            to_copy.append(asset)
    refusals = write_refusals(repo.root, [*(asset.target for asset in to_copy), LOCK])
    if refusals:
        raise Refused("\n".join(refusals))
    for asset in to_copy:
        content = (PLUGIN_ROOT / asset.source).read_bytes()
        if not dry_run:
            create_file(repo.root, asset.target, content, asset.executable)
        if asset is not CATALOG:
            lock[asset.target] = LockRow(
                asset.target, asset.source, plugin_sha, fingerprint(asset, content)
            )
        verb = "would copy" if dry_run else "copied"
        lines.append(f"{verb:<7} {asset.target} <- {asset.source}")
    if not dry_run:
        write_lock(repo.root, lock)
    lines.append(f"{'would write' if dry_run else 'wrote'} {LOCK}: {len(lock)} rows")
    return lines


def check_report(repo: Repo) -> list[str]:
    read_catalog(
        repo.root
    )  # a repo without the catalog is not bootstrapped: exit 3 first
    lock = read_lock(repo.root)
    lock_line = (
        f"{len(lock)} rows"
        if (repo.root / LOCK).is_file()
        else "missing, no copy is locked"
    )
    lines = [f"plugin    {PLUGIN_ROOT}", f"lock      {LOCK}: {lock_line}"]
    drift = asset_drift(repo, lock)
    lines += [
        f"{state:<9} {path} <- {source}: {STATES[state]}"
        for state, path, source in drift
    ]
    catalog = catalog_drift(repo.root)
    lines += catalog or [
        f"catalog   {CATALOG.target} states the template's jobs as the template does"
    ]
    hooks = hook_drift(repo.root, PLUGIN_ROOT)
    lines += hooks
    appendable = sum(finding.startswith("missing-job") for finding in catalog)
    to_apply = sum(state in SAFE for state, _, _ in drift) + appendable
    to_report = (
        sum(state in REPORTED for state, _, _ in drift)
        + len(catalog)
        - appendable
        + len(hooks)
    )
    lines.append(
        f"summary   {to_apply} for `update` or `append-jobs`, {to_report} to report"
    )
    return lines


def update_assets(
    root: Path, plugin_sha: str, paths: list[str], dry_run: bool
) -> list[str]:
    """Replace outdated copies with the plugin's version and lock unlocked ones; all or none."""
    lock = read_lock(root)
    planned: list[tuple[Asset, str]] = []
    refusals = []
    for path in dict.fromkeys(paths):
        asset = BY_TARGET.get(path)
        if asset is None:
            refusals.append(f"{path}: not a target in the plugin's asset list")
            continue
        state = asset_state(root, asset, lock_row_for(lock, asset))
        if state in SAFE:
            planned.append((asset, state))
        else:
            refusals.append(
                f"{path}: {state or 'no file'}; only outdated or unlocked copies are updated"
            )
    replaced = [asset.target for asset, state in planned if state == "outdated"]
    refusals += write_refusals(root, [*replaced, LOCK])
    if refusals:
        raise Refused("\n".join(refusals))
    lines = []
    for asset, state in planned:
        if state == "outdated":
            content = updated_content(root, asset)
            if not dry_run:
                overwrite_file(root, asset.target, content)
        else:
            content = (root / asset.target).read_bytes()
        lock[asset.target] = LockRow(
            asset.target, asset.source, plugin_sha, fingerprint(asset, content)
        )
        verb = {"outdated": "replaced", "unlocked": "locked"}[state]
        lines.append(
            f"{'would be ' if dry_run else ''}{verb} {asset.target} <- {asset.source}"
        )
    if not dry_run:
        write_lock(root, lock)
    return lines


def plugin_sha(value: str) -> str:
    if not PLUGIN_SHA.fullmatch(value):
        raise argparse.ArgumentTypeError(
            "expected the plugin's commit, 7 to 40 lowercase hex characters"
        )
    return value


class HelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Measures each VERB with its indentation, as argparse does from Python 3.12.

    Python 3.11's argparse measures sub-commands after their extra indentation is
    undone, so `append-jobs` got a line of its own and --help a line more (#178).
    """

    def add_argument(self, action: argparse.Action) -> None:
        super().add_argument(action)
        if action.help is argparse.SUPPRESS:
            return
        for subaction in self._iter_indented_subactions(action):
            length = len(self._format_action_invocation(subaction))
            self._action_max_length = max(
                self._action_max_length, length + self._current_indent
            )


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="maintenance-assets.py",
        description=__doc__.splitlines()[0].split(" - ", 1)[1],
        epilog=HELP_EPILOG,
        formatter_class=HelpFormatter,
    )
    verbs = ap.add_subparsers(dest="verb", required=True, metavar="VERB")
    dry_run_help = "print what would change, write nothing"
    sha_help = (
        "the plugin's commit for the lock; required where the plugin cannot tell it"
    )
    copy = verbs.add_parser(
        "copy", help="bootstrap: copy the missing applicable assets, lock them"
    )
    copy.add_argument("--ci", required=True, choices=CI_SYSTEMS)
    copy.add_argument("--plugin-sha", type=plugin_sha, metavar="SHA", help=sha_help)
    copy.add_argument("--dry-run", action="store_true", help=dry_run_help)
    check = verbs.add_parser(
        "check", help="asset-drift, read-only: report copy and catalog drift"
    )
    check.add_argument("--ci", required=True, choices=CI_SYSTEMS)
    update = verbs.add_parser(
        "update", help="asset-drift: replace outdated copies, lock unlocked ones"
    )
    update.add_argument("--plugin-sha", type=plugin_sha, metavar="SHA", help=sha_help)
    update.add_argument("--dry-run", action="store_true", help=dry_run_help)
    update.add_argument(
        "paths", nargs="+", metavar="PATH", help="target paths as `check` prints them"
    )
    append = verbs.add_parser(
        "append-jobs", help="asset-drift: append missing template jobs"
    )
    append.add_argument("--dry-run", action="store_true", help=dry_run_help)
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = parser()
    args = ap.parse_args(argv)
    if args.verb in ("copy", "update") and args.plugin_sha is None:
        args.plugin_sha = own_commit()
        if args.plugin_sha is None:
            ap.error(NO_PLUGIN_SHA.format(root=PLUGIN_ROOT))
    try:
        root = repo_root()
        if args.verb == "copy":
            lines = copy_assets(Repo(root, args.ci), args.plugin_sha, args.dry_run)
        elif args.verb == "check":
            lines = check_report(Repo(root, args.ci))
        elif args.verb == "update":
            lines = update_assets(root, args.plugin_sha, args.paths, args.dry_run)
        else:
            lines = append_jobs(root, args.dry_run)
    except RepoProblem as exc:
        print(exc, file=sys.stderr)
        return 3
    except Refused as exc:
        print(exc, file=sys.stderr)
        return 4
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
