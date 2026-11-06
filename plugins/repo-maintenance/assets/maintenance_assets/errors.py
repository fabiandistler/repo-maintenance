"""The exceptions maintenance-assets.py's main() turns into exit codes."""

from __future__ import annotations


class RepoProblem(Exception):
    """The target repo cannot be worked on; main() prints it and exits 3."""


class CatalogUnreadable(RepoProblem):
    """MAINTENANCE.md has no job table this script can read."""


class Refused(Exception):
    """A write would be unsafe; main() prints the reasons and exits 4. Nothing was written."""
