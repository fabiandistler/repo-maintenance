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
file's location (Plugin.installed() in maintenance_assets/asset_list.py), the target repo
from the working directory. The code lives in the
maintenance_assets package next to this file, one module per topic (see its __init__.py).

Exit codes: --help lists the ones this script uses (HELP_EPILOG below).
Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md
(repo fabiandistler/repo-maintenance).

Part of: plugin `repo-maintenance`, skill `maintenance-run` (bootstrap, job asset-drift).
"""

from __future__ import annotations

import argparse
import sys

from maintenance_assets import lock
from maintenance_assets.asset_list import Plugin, Repo
from maintenance_assets.catalog import append_jobs
from maintenance_assets.errors import Refused, RepoProblem
from maintenance_assets.repo import repo_root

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


def plugin_sha(value: str) -> str:
    if not Plugin.COMMIT.fullmatch(value):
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
    copy.add_argument("--ci", required=True, choices=Repo.CI_SYSTEMS)
    copy.add_argument("--plugin-sha", type=plugin_sha, metavar="SHA", help=sha_help)
    copy.add_argument("--dry-run", action="store_true", help=dry_run_help)
    check = verbs.add_parser(
        "check", help="asset-drift, read-only: report copy and catalog drift"
    )
    check.add_argument("--ci", required=True, choices=Repo.CI_SYSTEMS)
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
    plugin = Plugin.installed()
    if args.verb in ("copy", "update"):
        plugin = Plugin(plugin.root, args.plugin_sha or plugin.commit)
        if plugin.commit is None:
            ap.error(NO_PLUGIN_SHA.format(root=plugin.root))
    try:
        repo = Repo(repo_root(), getattr(args, "ci", None))
        if args.verb == "copy":
            lines = lock.copy(plugin, repo, args.dry_run)
        elif args.verb == "check":
            lines = lock.check(plugin, repo)
        elif args.verb == "update":
            lines = lock.update(plugin, repo, args.paths, args.dry_run)
        else:
            lines = append_jobs(repo.root, plugin, args.dry_run)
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
