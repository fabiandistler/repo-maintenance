"""What the plugin ships: each asset's source in the plugin, its target path in the repo,
and the repo facts it applies to (CI system and marker files at the repo root)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

# assets/maintenance_assets/asset_list.py -> the plugin root
PLUGIN_ROOT = Path(__file__).resolve().parent.parent.parent
CI_SYSTEMS = ("github", "azure", "none")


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

    @property
    def pinned(self) -> bool:
        """A workflow whose action pins the target repo owns."""
        return self.source.startswith("assets/ci/")


def _always(repo: Repo) -> bool:
    return True


# Copied once and then owned by the repo: its rows and local edits are its own, so it
# has no lock row. `check` and `append-jobs` compare its job table with the template's.
CATALOG = Asset("assets/MAINTENANCE.template.md", "MAINTENANCE.md", _always)

ASSETS = (
    Asset("assets/maintenance-scan.sh", "scripts/maintenance-scan.sh", _always),
    # Always with DESCRIPTION: maintenance-r-advisories.py imports it.
    Asset(
        "assets/maintenance-new-deps.py",
        "scripts/maintenance-new-deps.py",
        lambda r: (
            r.has("DESCRIPTION")
            or (r.ci == "github" and r.has("pyproject.toml", "requirements.txt"))
        ),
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
    # Run by both gates, so it follows them, not a language marker.
    Asset(
        "assets/maintenance-instruction-unicode.py",
        "scripts/maintenance-instruction-unicode.py",
        lambda r: r.ci in ("github", "azure"),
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
        lambda r: (
            r.ci == "github"
            and r.has("pyproject.toml", "requirements.txt", "DESCRIPTION")
        ),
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
BY_TARGET = {asset.target: asset for asset in ASSETS}
