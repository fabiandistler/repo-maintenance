"""What the plugin ships: each asset's source in the plugin, its target path in the repo,
and the repo facts it applies to (CI system, marker files at the repo root, and the hooks
its .pre-commit-config.yaml runs); and the plugin itself, its root and its commit (#342)."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from maintenance_assets.hook_fragments import configured_hooks

CI_SYSTEMS = ("github", "azure", "none")
# A plugin commit as the lock records it, and as a marketplace cache directory is named.
PLUGIN_SHA = re.compile(r"[0-9a-f]{7,40}")


@dataclass(frozen=True)
class Plugin:
    """The plugin the assets come from: its root, and its commit (None where the plugin
    cannot tell it)."""

    COMMIT: ClassVar[re.Pattern[str]] = PLUGIN_SHA

    root: Path
    commit: str | None

    @classmethod
    def at(cls, root: Path) -> Plugin:
        """The plugin at `root`, with its commit where the plugin can tell it.

        Claude Code names a marketplace cache directory after the commit; a checkout has
        its HEAD. The checkout must track the plugin: a home directory under Git that
        merely contains a synced copy would lend its own HEAD.
        """
        if PLUGIN_SHA.fullmatch(root.name):
            return cls(root, root.name)
        git = ["git", "-C", str(root)]
        in_head = subprocess.run(
            [*git, "cat-file", "-e", "HEAD:./.claude-plugin/plugin.json"],
            capture_output=True,
            check=False,
        )
        if in_head.returncode != 0:
            return cls(root, None)
        head = subprocess.run(
            [*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        )
        return cls(root, head.stdout.strip())

    @classmethod
    def installed(cls) -> Plugin:
        """The plugin this package belongs to."""
        # assets/maintenance_assets/asset_list.py -> the plugin root
        return cls.at(Path(__file__).resolve().parent.parent.parent)


@dataclass(frozen=True)
class Repo:
    """The target repo: its root, and its CI system (None where the verb takes no --ci)."""

    CI_SYSTEMS: ClassVar[tuple[str, ...]] = CI_SYSTEMS

    root: Path
    ci: str | None = None

    def has(self, *markers: str) -> bool:
        """True if any of the marker files exists at the repo root."""
        return any((self.root / marker).is_file() for marker in markers)

    def has_bats_tests(self) -> bool:
        """True if test/ or tests/ holds a Bats file: the repo tests Bash code."""
        return any(
            any(self.root.glob(pattern)) for pattern in ("test/*.bats", "tests/*.bats")
        )

    def runs_hook(self, hook_id: str) -> bool:
        """True if the repo's .pre-commit-config.yaml has a hook stanza with this id."""
        return any(key[1] == hook_id for key in configured_hooks(self.root))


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
    # The deps-audit job, sourced by the scanner, which exits 3 without it.
    Asset(
        "assets/maintenance-scan-update-automation.sh",
        "scripts/maintenance-scan-update-automation.sh",
        _always,
    ),
    # Sourced by the scanner's mutation-survivors, which exits 3 without it. The language
    # backends, maintenance-mutation-<lang>, are listed with the markers they need.
    Asset(
        "assets/maintenance-scan-mutation.sh",
        "scripts/maintenance-scan-mutation.sh",
        _always,
    ),
    # The Bash backend of mutation-survivors, called by the scanner next to it. The marker is
    # deliberately shallow to exclude nested vendored Bats suites; mapping can find deeper tests.
    Asset(
        "assets/maintenance-mutation-bash",
        "scripts/maintenance-mutation-bash",
        lambda r: r.has_bats_tests(),
    ),
    # The R backend of the mutation-survivors job (#237): the wrapper next to the scanner, as
    # its contract wants, and the R driver it runs. muttest needs an R package to load.
    Asset(
        "assets/maintenance-mutation-r",
        "scripts/maintenance-mutation-r",
        lambda r: r.has("DESCRIPTION"),
    ),
    Asset(
        "assets/maintenance-mutation-r.R",
        "scripts/maintenance-mutation-r.R",
        lambda r: r.has("DESCRIPTION"),
    ),
    # The Python backend of the scanner's mutation-survivors (#238); the scanner runs it from
    # its own directory. It runs the repo's tests, so it follows the Python markers only. It
    # imports the two modules after it from its own directory: copy the three together.
    Asset(
        "assets/maintenance-mutation-python",
        "scripts/maintenance-mutation-python",
        lambda r: r.has("pyproject.toml", "requirements.txt"),
    ),
    Asset(
        "assets/maintenance_mutation_suite.py",
        "scripts/maintenance_mutation_suite.py",
        lambda r: r.has("pyproject.toml", "requirements.txt"),
    ),
    Asset(
        "assets/maintenance_mutation_hook.py",
        "scripts/maintenance_mutation_hook.py",
        lambda r: r.has("pyproject.toml", "requirements.txt"),
    ),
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
    # setup-hooks.sh writes it with the hook config; tracked here so a plugin change
    # reaches the copy (#211). Keyed to the hook, not to the file: a repo whose config
    # does not run the hook never reads `absent`, and `copy` never adds the file there.
    Asset(
        "skills/prek-hooks/references/check-file-tokens.sh",
        "scripts/hooks/check-file-tokens.sh",
        lambda r: r.runs_hook("check-file-tokens"),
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
    # Installs the runtime set from uv.lock with `uv sync --locked`.
    Asset(
        "assets/ci/github-licenses.yml",
        ".github/workflows/maintenance-licenses.yml",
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
