"""maintenance/assets.lock: one tab-separated row per copied asset (path, source, plugin
commit, SHA-256 of the copy as written), and the fingerprint that SHA-256 is taken of."""

from __future__ import annotations

import dataclasses
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from maintenance_assets.asset_list import Asset
from maintenance_assets.errors import RepoProblem
from maintenance_assets.pins import PIN_PLACEHOLDER, pinned_use, repin
from maintenance_assets.safe_write import overwrite_file

LOCK = "maintenance/assets.lock"
LOCK_HEADER = ("path", "source", "plugin_sha", "sha256")
PLUGIN_SHA = re.compile(r"[0-9a-f]{7,40}")
SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class LockRow:
    path: str
    source: str
    plugin_sha: str
    sha256: str


def sha256_of(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def fingerprint(asset: Asset, content: bytes) -> str:
    """The lock's sha256: raw for scripts, pin-normalized for workflows."""
    if not asset.pinned:
        return sha256_of(content)
    lines = content.decode("utf-8").splitlines(keepends=True)
    normalized = [
        repin(line, use, PIN_PLACEHOLDER) if (use := pinned_use(line)) else line
        for line in lines
    ]
    return sha256_of("".join(normalized).encode("utf-8"))


def read_lock(root: Path) -> dict[str, LockRow]:
    """The lock's rows by path; none in a repo bootstrapped before the lock existed."""
    lock = root / LOCK
    if not lock.is_file():
        return {}
    lines = lock.read_text(encoding="utf-8").splitlines()
    if not lines or tuple(lines[0].split("\t")) != LOCK_HEADER:
        raise RepoProblem(
            f"{LOCK} line 1: expected the tab-separated header {' '.join(LOCK_HEADER)}."
        )
    rows: dict[str, LockRow] = {}
    for number, line in enumerate(lines[1:], start=2):
        fields = line.split("\t")
        if len(fields) != len(LOCK_HEADER):
            raise RepoProblem(
                f"{LOCK} line {number}: expected {len(LOCK_HEADER)} tab-separated fields."
            )
        row = LockRow(*fields)
        if not SHA256.fullmatch(row.sha256):
            raise RepoProblem(
                f"{LOCK} line {number}: field sha256 must be 64 lowercase hex characters."
            )
        if not PLUGIN_SHA.fullmatch(row.plugin_sha):
            raise RepoProblem(
                f"{LOCK} line {number}: field plugin_sha must be 7 to 40 lowercase hex characters."
            )
        if row.path in rows:
            raise RepoProblem(
                f"{LOCK} line {number}: field path repeats an earlier row."
            )
        rows[row.path] = row
    return rows


def write_lock(root: Path, rows: dict[str, LockRow]) -> None:
    lines = ["\t".join(LOCK_HEADER)]
    lines += ["\t".join(dataclasses.astuple(rows[path])) for path in sorted(rows)]
    overwrite_file(root, LOCK, ("\n".join(lines) + "\n").encode("utf-8"))


def lock_row_for(lock: dict[str, LockRow], asset: Asset) -> LockRow | None:
    row = lock.get(asset.target)
    return row if row is not None and row.source == asset.source else None
