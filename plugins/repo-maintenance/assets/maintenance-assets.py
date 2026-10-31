#!/usr/bin/env python3
"""maintenance-assets - the plugin assets the bootstrap copies into a target repo.

ASSETS below is the one list of what the maintenance-run bootstrap vendors: each asset's
source in the plugin, its target path in the repo, and the repo facts it applies to (CI
system and marker files at the repo root). `copy` copies every applicable asset the repo
does not have yet. It never overwrites an existing file; such a file (a gate the repo
already had, for example) is printed as `kept`.

Runs from the plugin, never as a vendored copy: the plugin root is resolved from this
file's location, the target repo from the working directory.

Part of: plugin `repo-maintenance`, skill `maintenance-run` (bootstrap).
"""

from __future__ import annotations

import argparse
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
"""


class RepoProblem(Exception):
    """The target repo cannot be worked on; main() prints it and exits 3."""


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


def copy_assets(repo: Repo, dry_run: bool) -> list[str]:
    """Copy every applicable asset whose target does not exist; one output line each."""
    lines = []
    for asset in (CATALOG, *ASSETS):
        if not asset.applies(repo):
            continue
        target = repo.root / asset.target
        if target.exists() or target.is_symlink():
            lines.append(f"kept    {asset.target} (exists, not overwritten)")
            continue
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((PLUGIN_ROOT / asset.source).read_bytes())
            if asset.executable:
                target.chmod(0o755)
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
    except RepoProblem as exc:
        print(exc, file=sys.stderr)
        return 3
    print("\n".join(copy_assets(repo, args.dry_run)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
