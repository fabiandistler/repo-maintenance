"""The asset lock: the plugin assets a target repo carries, copied, checked and updated
against maintenance/assets.lock (#346).

Interface, each taking the target `Repo` and the `Plugin` the assets come from (its commit
is the one the lock records) and returning the report lines maintenance-assets.py prints:

  copy    bootstrap: copy the applicable assets the repo is missing, and lock them
  check   the asset-drift report: each asset against its lock row and the plugin, the
          catalog against the template, the hook config against the prek fragments, and
          the summary line; read-only
  update  replace outdated copies, lock unlocked ones; all or none

and `fingerprint`, the SHA-256 the lock records, which target repos store and tests write
rows with. The lock has one tab-separated row per copied asset: path, source, plugin
commit, and the fingerprint of the copy as written.

Every write goes through `_write`, which checks each path, the lock file included, for a
symlink before it writes anything.
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from maintenance_assets.asset_list import (
    ASSETS,
    BY_TARGET,
    CATALOG,
    PLUGIN_SHA,
    Asset,
    Plugin,
    Repo,
)
from maintenance_assets.catalog import catalog_drift, read_catalog
from maintenance_assets.errors import Refused, RepoProblem
from maintenance_assets.hook_fragments import hook_drift
from maintenance_assets.pins import (
    PIN_PLACEHOLDER,
    pinned_use,
    repin,
    repo_pins,
    with_repo_pins,
)
from maintenance_assets.safe_write import create_file, overwrite_file, write_refusals

LOCK = "maintenance/assets.lock"
LOCK_HEADER = ("path", "source", "plugin_sha", "sha256")
SHA256 = re.compile(r"[0-9a-f]{64}")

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


@dataclass(frozen=True)
class LockRow:
    path: str
    source: str
    plugin_sha: str
    sha256: str


def _sha256_of(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def fingerprint(asset: Asset, content: bytes) -> str:
    """The lock's sha256: raw for scripts, pin-normalized for workflows."""
    if not asset.pinned:
        return _sha256_of(content)
    lines = content.decode("utf-8").splitlines(keepends=True)
    normalized = [
        repin(line, use, PIN_PLACEHOLDER) if (use := pinned_use(line)) else line
        for line in lines
    ]
    return _sha256_of("".join(normalized).encode("utf-8"))


# --- the lock file -----------------------------------------------------------------------


def _read_lock(root: Path) -> dict[str, LockRow]:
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


def _lock_content(rows: dict[str, LockRow]) -> bytes:
    lines = ["\t".join(LOCK_HEADER)]
    lines += ["\t".join(dataclasses.astuple(rows[path])) for path in sorted(rows)]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _row_for(lock: dict[str, LockRow], asset: Asset) -> LockRow | None:
    row = lock.get(asset.target)
    return row if row is not None and row.source == asset.source else None


def _write(
    repo: Repo,
    lock: dict[str, LockRow],
    writes: list[tuple[Asset, bytes]],
    *,
    create: bool,
    dry_run: bool,
    refusals: list[str],
) -> None:
    """Write each (asset, content) and then the lock, all or none: refuse first if any
    path, the lock file included, would be written through a symlink. The one place in
    this module that writes."""
    refusals = refusals + write_refusals(
        repo.root, [*(asset.target for asset, _ in writes), LOCK]
    )
    if refusals:
        raise Refused("\n".join(refusals))
    if dry_run:
        return
    for asset, content in writes:
        if create:
            create_file(repo.root, asset.target, content, asset.executable)
        else:
            overwrite_file(repo.root, asset.target, content)
    overwrite_file(repo.root, LOCK, _lock_content(lock))


# --- asset states ------------------------------------------------------------------------


def _state(plugin: Plugin, root: Path, asset: Asset, row: LockRow | None) -> str | None:
    """The asset's state in the repo (a STATES key); None without a file and a lock row."""
    target = root / asset.target
    if target.is_symlink():
        return "symlink"
    if not target.exists():
        return "deleted" if row else None
    content = target.read_bytes()
    local = fingerprint(asset, content)
    if local == fingerprint(asset, (plugin.root / asset.source).read_bytes()):
        return "current" if row and row.sha256 == local else "unlocked"
    if row is None:
        return "unknown"
    if row.sha256 != local:
        return "adapted"
    if asset.pinned and any(len(refs) > 1 for refs in repo_pins(content).values()):
        return "pinned-twice"
    return "outdated"


def _drift(
    plugin: Plugin, repo: Repo, lock: dict[str, LockRow]
) -> list[tuple[str, str, str]]:
    """(state, path, source) for every asset with a file, a lock row, or that applies."""
    drift = []
    for asset in ASSETS:
        state = _state(plugin, repo.root, asset, _row_for(lock, asset))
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


def _updated_content(plugin: Plugin, root: Path, asset: Asset) -> bytes:
    """What `update` writes for an outdated copy."""
    plugin_content = (plugin.root / asset.source).read_bytes()
    if not asset.pinned:
        return plugin_content
    return with_repo_pins(plugin_content, repo_pins((root / asset.target).read_bytes()))


def _locked(plugin: Plugin, asset: Asset, content: bytes) -> LockRow:
    """The lock row for `content` written from `plugin`, whose commit the caller set."""
    assert plugin.commit is not None, "the caller sets the plugin's commit"
    return LockRow(
        asset.target, asset.source, plugin.commit, fingerprint(asset, content)
    )


# --- interface ---------------------------------------------------------------------------


def copy(plugin: Plugin, repo: Repo, dry_run: bool) -> list[str]:
    """Copy every applicable asset whose target does not exist, and lock the copies."""
    lock = _read_lock(repo.root)
    lines = []
    writes = []
    for asset in (CATALOG, *ASSETS):
        if not asset.applies(repo):
            continue
        target = repo.root / asset.target
        if target.is_symlink():
            lines.append(f"kept    {asset.target} (symlink, not a copy: skipped)")
        elif target.exists():
            lines.append(f"kept    {asset.target} (exists, not overwritten)")
        else:
            writes.append((asset, (plugin.root / asset.source).read_bytes()))
    for asset, content in writes:
        if asset is not CATALOG:
            lock[asset.target] = _locked(plugin, asset, content)
        verb = "would copy" if dry_run else "copied"
        lines.append(f"{verb:<7} {asset.target} <- {asset.source}")
    _write(repo, lock, writes, create=True, dry_run=dry_run, refusals=[])
    lines.append(f"{'would write' if dry_run else 'wrote'} {LOCK}: {len(lock)} rows")
    return lines


def check(plugin: Plugin, repo: Repo) -> list[str]:
    """The asset-drift report, ending in its summary line; writes nothing."""
    # A repo without the catalog is not bootstrapped: exit 3 first.
    read_catalog(repo.root)
    lock = _read_lock(repo.root)
    lock_line = (
        f"{len(lock)} rows"
        if (repo.root / LOCK).is_file()
        else "missing, no copy is locked"
    )
    lines = [f"plugin    {plugin.root}", f"lock      {LOCK}: {lock_line}"]
    drift = _drift(plugin, repo, lock)
    lines += [
        f"{state:<9} {path} <- {source}: {STATES[state]}"
        for state, path, source in drift
    ]
    catalog = catalog_drift(repo.root, plugin)
    lines += catalog or [
        f"catalog   {CATALOG.target} states the template's jobs as the template does"
    ]
    hooks = hook_drift(repo.root, plugin.root)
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


def update(plugin: Plugin, repo: Repo, paths: list[str], dry_run: bool) -> list[str]:
    """Replace outdated copies with the plugin's version and lock unlocked ones; all or none."""
    lock = _read_lock(repo.root)
    planned: list[tuple[Asset, str]] = []
    refusals = []
    for path in dict.fromkeys(paths):
        asset = BY_TARGET.get(path)
        if asset is None:
            refusals.append(f"{path}: not a target in the plugin's asset list")
            continue
        state = _state(plugin, repo.root, asset, _row_for(lock, asset))
        if state in SAFE:
            planned.append((asset, state))
        else:
            refusals.append(
                f"{path}: {state or 'no file'}; only outdated or unlocked copies are updated"
            )
    lines = []
    writes = []
    for asset, state in planned:
        if state == "outdated":
            content = _updated_content(plugin, repo.root, asset)
            writes.append((asset, content))
        else:
            content = (repo.root / asset.target).read_bytes()
        lock[asset.target] = _locked(plugin, asset, content)
        verb = {"outdated": "replaced", "unlocked": "locked"}[state]
        lines.append(
            f"{'would be ' if dry_run else ''}{verb} {asset.target} <- {asset.source}"
        )
    _write(repo, lock, writes, create=False, dry_run=dry_run, refusals=refusals)
    return lines
