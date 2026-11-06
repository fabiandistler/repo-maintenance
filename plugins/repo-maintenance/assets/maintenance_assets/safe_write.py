"""Writes into the target repo that never follow or replace a symlink."""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path


def symlinked_ancestor(root: Path, relative: str) -> str | None:
    """The first directory between root and root/relative that is a symlink, if any."""
    parents = Path(relative).parts[:-1]
    for depth in range(1, len(parents) + 1):
        ancestor = Path(*parents[:depth])
        if (root / ancestor).is_symlink():
            return ancestor.as_posix()
    return None


def write_refusals(root: Path, relatives: Iterable[str]) -> list[str]:
    """One reason per file whose write would go through a symlink."""
    reasons = []
    for relative in relatives:
        if ancestor := symlinked_ancestor(root, relative):
            reasons.append(
                f"{relative}: parent directory {ancestor} is a symlink; not writing through it"
            )
        elif (root / relative).is_symlink():
            reasons.append(f"{relative}: is a symlink; not writing through it")
    return reasons


def create_file(root: Path, relative: str, content: bytes, executable: bool) -> None:
    """Create root/relative. Callers check write_refusals() first; O_EXCL and
    O_NOFOLLOW keep the open itself from following or replacing a symlink."""
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o666)
    with os.fdopen(fd, "wb") as handle:
        if executable:
            os.fchmod(handle.fileno(), 0o755)
        handle.write(content)


def overwrite_file(root: Path, relative: str, content: bytes) -> None:
    """Write root/relative, creating it if needed; an existing file keeps its mode.
    Callers check write_refusals() first; O_NOFOLLOW keeps the open from following a symlink."""
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o666)
    with os.fdopen(fd, "wb") as handle:
        handle.write(content)
