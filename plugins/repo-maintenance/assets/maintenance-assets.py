#!/usr/bin/env python3
"""maintenance-assets - the plugin assets the bootstrap copies into a target repo.

ASSETS below is the one list of what the maintenance-run bootstrap vendors: each asset's
source in the plugin, its target path in the repo, and the repo facts it applies to (CI
system and marker files at the repo root). `copy` copies every applicable asset the repo
does not have yet. It never overwrites an existing file; such a file (a gate the repo
already had, for example) is printed as `kept`, and a symlink at the target is skipped
the same way. It never writes through a symlinked directory: if a directory between the
repo root and a target is a symlink, it refuses before writing anything.

Runs from the plugin, never as a vendored copy: the plugin root is resolved from this
file's location, the target repo from the working directory.

Part of: plugin `repo-maintenance`, skill `maintenance-run` (bootstrap).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
CI_SYSTEMS = ("github", "azure", "none")

HELP_EPILOG = """\
CI is the repo's CI system: github (GitHub Actions), azure (Azure Pipelines) or none.
Examples:
  python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" copy --ci github --dry-run
  python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" copy --ci none
Exit codes:
  0  done
  2  usage error
  3  environment: the working directory is not inside a Git repository
  4  refused: a target's parent directory is a symlink; nothing was written
"""


class RepoProblem(Exception):
    """The target repo cannot be worked on; main() prints it and exits 3."""


class Refused(Exception):
    """A write would be unsafe; main() prints the reasons and exits 4. Nothing was written."""


@dataclass(frozen=True)
class Repo:
    root: Path
    ci: str

    def has(self, *markers: str) -> bool:
        """True if any of the marker files exists at the repo root."""
        return any((self.root / marker).is_file() for marker in markers)


@dataclass(frozen=True)
class Asset:
    source: str  # relative to the plugin root
    target: str  # relative to the repo root
    applies: Callable[[Repo], bool]

    @property
    def executable(self) -> bool:
        return self.target.startswith("scripts/")


def _always(repo: Repo) -> bool:
    return True


CATALOG = Asset("assets/MAINTENANCE.template.md", "MAINTENANCE.md", _always)

ASSETS = (
    Asset("assets/maintenance-scan.sh", "scripts/maintenance-scan.sh", _always),
    # Always with DESCRIPTION: maintenance-r-advisories.py imports it.
    Asset(
        "assets/maintenance-new-deps.py",
        "scripts/maintenance-new-deps.py",
        lambda r: r.has("DESCRIPTION")
        or (r.ci == "github" and r.has("pyproject.toml", "requirements.txt")),
    ),
    Asset(
        "assets/maintenance-r-advisories.py",
        "scripts/maintenance-r-advisories.py",
        lambda r: r.has("DESCRIPTION"),
    ),
    Asset(
        "assets/maintenance-python-eol.py",
        "scripts/maintenance-python-eol.py",
        lambda r: r.ci == "github" and r.has("pyproject.toml", ".python-version"),
    ),
    Asset(
        "assets/ci/github-maintenance-gate.yml",
        ".github/workflows/maintenance-gate.yml",
        lambda r: r.ci == "github",
    ),
    Asset(
        "assets/ci/github-deps-audit.yml",
        ".github/workflows/maintenance-deps-audit.yml",
        lambda r: r.ci == "github" and r.has("uv.lock"),
    ),
    # Needs scripts/maintenance-new-deps.py, which the same markers select.
    Asset(
        "assets/ci/github-new-deps.yml",
        ".github/workflows/maintenance-new-deps.yml",
        lambda r: r.ci == "github" and r.has("pyproject.toml", "requirements.txt", "DESCRIPTION"),
    ),
    # Needs scripts/maintenance-python-eol.py, which the same markers select.
    Asset(
        "assets/ci/github-python-eol.yml",
        ".github/workflows/maintenance-python-eol.yml",
        lambda r: r.ci == "github" and r.has("pyproject.toml", ".python-version"),
    ),
    Asset(
        "assets/ci/azure-maintenance-gate.yml",
        "azure-maintenance-gate.yml",
        lambda r: r.ci == "azure",
    ),
)


def repo_root() -> Path:
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        raise RepoProblem("Not inside a Git repository: run from the target repo.")
    return Path(proc.stdout.strip())


def symlinked_ancestor(root: Path, relative: str) -> str | None:
    """The first directory between root and root/relative that is a symlink, if any."""
    parents = Path(relative).parts[:-1]
    for depth in range(1, len(parents) + 1):
        ancestor = Path(*parents[:depth])
        if (root / ancestor).is_symlink():
            return ancestor.as_posix()
    return None


def create_file(root: Path, relative: str, content: bytes, executable: bool) -> None:
    """Create root/relative. Callers check symlinked_ancestor() first; O_EXCL and
    O_NOFOLLOW keep the open itself from following or replacing a symlink."""
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o666)
    with os.fdopen(fd, "wb") as handle:
        if executable:
            os.fchmod(handle.fileno(), 0o755)
        handle.write(content)


def copy_assets(repo: Repo, dry_run: bool) -> list[str]:
    """Copy every applicable asset whose target does not exist; one output line each."""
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
    refusals = [
        f"{asset.target}: parent directory {ancestor} is a symlink; not writing through it"
        for asset in to_copy
        if (ancestor := symlinked_ancestor(repo.root, asset.target))
    ]
    if refusals:
        raise Refused("\n".join(refusals))
    for asset in to_copy:
        if not dry_run:
            content = (PLUGIN_ROOT / asset.source).read_bytes()
            create_file(repo.root, asset.target, content, asset.executable)
        verb = "would copy" if dry_run else "copied"
        lines.append(f"{verb:<7} {asset.target} <- {asset.source}")
    return lines


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="maintenance-assets.py",
        description=__doc__.splitlines()[0].split(" - ", 1)[1],
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    verbs = ap.add_subparsers(dest="verb", required=True, metavar="copy")
    copy = verbs.add_parser("copy", help="bootstrap: copy the missing applicable assets")
    copy.add_argument("--ci", required=True, choices=CI_SYSTEMS)
    copy.add_argument("--dry-run", action="store_true", help="print, write nothing")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        repo = Repo(repo_root(), args.ci)
        print("\n".join(copy_assets(repo, args.dry_run)))
    except RepoProblem as exc:
        print(exc, file=sys.stderr)
        return 3
    except Refused as exc:
        print(exc, file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
