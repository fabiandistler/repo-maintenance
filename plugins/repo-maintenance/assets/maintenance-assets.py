#!/usr/bin/env python3
"""maintenance-assets - the plugin assets a target repo carries, and their drift.

ASSETS below is the one list of what the maintenance-run bootstrap vendors: each asset's
source in the plugin, its target path in the repo, and the repo facts it applies to (CI
system and marker files at the repo root). The repo's maintenance/assets.lock has one row
per copied asset: its path, its source, the plugin commit it came from, and the SHA-256 of
the copy as written. For the CI workflows (assets/ci/) that hash is pin-normalized: the ref
and trailing comment of every `uses: <action>@<ref>  # vX` are replaced by a placeholder
first, because the action pins belong to the target repo and its Dependabot.

  copy         bootstrap: copy the applicable assets the repo is missing, and lock them
  check        job asset-drift, read-only: each copy against its lock row and the installed
               plugin, and the catalog's job table against the template's
  update       job asset-drift: replace outdated copies, lock unlocked ones
  append-jobs  job asset-drift: append template jobs missing from MAINTENANCE.md

The hash rule: a copy that still matches its lock row while the plugin changed is
`outdated`, the one state in which replacing it loses nothing. A copy that no longer
matches its row was adapted here, and a copy without a row that differs from the plugin
cannot be told apart from one; both are only reported. A difference in pins only is no
difference. Nothing overwrites an existing file except `update` on an outdated copy; for a
workflow it takes the content from the plugin and keeps the repo's pin of every action the
repo already uses, and a workflow that pins one action to two refs is only reported.

A symlink at a target is skipped as "not a copy", and no write goes through a symlinked
directory: if a directory between the repo root and a file to write is a symlink, the verb
refuses before writing anything.

Runs from the plugin, never as a vendored copy: the plugin root is resolved from this
file's location, the target repo from the working directory.

Exit codes: --help lists the ones this script uses (HELP_EPILOG below).
Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md
(repo fabiandistler/repo-maintenance).

Part of: plugin `repo-maintenance`, skill `maintenance-run` (bootstrap, job asset-drift).
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
CI_SYSTEMS = ("github", "azure", "none")
LOCK = "maintenance/assets.lock"
LOCK_HEADER = ("path", "source", "plugin_sha", "sha256")
PLUGIN_SHA = re.compile(r"[0-9a-f]{7,40}")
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

HELP_EPILOG = """\
CI: github, azure or none. SHA: the installed plugin's commit, basename of ${CLAUDE_PLUGIN_ROOT}.
Examples:
  python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" check --ci github
  python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" update \\
    --plugin-sha "$(basename "${CLAUDE_PLUGIN_ROOT}")" scripts/maintenance-scan.sh
Exit codes: 0 done (check: also with findings), 2 usage, 3 environment (no Git repo,
  MAINTENANCE.md missing, malformed lock or job table), 4 refused (a path that is not
  outdated or unlocked, or a symlinked parent directory); nothing was written
"""


class RepoProblem(Exception):
    """The target repo cannot be worked on; main() prints it and exits 3."""


class CatalogUnreadable(RepoProblem):
    """MAINTENANCE.md has no job table this script can read."""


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

    @property
    def pinned(self) -> bool:
        """A workflow whose action pins the target repo owns."""
        return self.source.startswith("assets/ci/")


def _always(repo: Repo) -> bool:
    return True


# Copied once and then owned by the repo: its rows and run history are local state, so it
# has no lock row. `check` and `append-jobs` compare its job table with the template's.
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
BY_TARGET = {asset.target: asset for asset in ASSETS}


def repo_root() -> Path:
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        raise RepoProblem("Not inside a Git repository: run from the target repo.")
    return Path(proc.stdout.strip())


# --- writing -----------------------------------------------------------------------------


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


# --- the lock ----------------------------------------------------------------------------


@dataclass(frozen=True)
class LockRow:
    path: str
    source: str
    plugin_sha: str
    sha256: str


def sha256_of(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


# `uses: owner/repo/path@ref  # v1.2.3`, as a step's first key or below `- name:`.
USES = re.compile(r"(?P<lead>\s*(?:-\s+)?uses:\s+)(?P<action>[^\s@#'\"]+)@(?P<ref>[^\s#'\"]+)(?P<comment>\s+#.*)?")
PIN_PLACEHOLDER = "<pin>"


def pinned_use(line: str) -> re.Match[str] | None:
    """The `uses:` match of a workflow line that pins a remote action; local (`./`) and
    `docker://` uses are not pins the repo's Dependabot moves."""
    use = USES.fullmatch(line.rstrip("\r\n"))
    if use and not use["action"].startswith(("./", "docker://")):
        return use
    return None


def repin(line: str, use: re.Match[str], ref_and_comment: str) -> str:
    ending = line[len(line.rstrip("\r\n")) :]
    return f"{use['lead']}{use['action']}@{ref_and_comment}{ending}"


def fingerprint(asset: Asset, content: bytes) -> str:
    """The lock's sha256: raw for scripts, pin-normalized for workflows."""
    if not asset.pinned:
        return sha256_of(content)
    lines = content.decode("utf-8").splitlines(keepends=True)
    normalized = [repin(line, use, PIN_PLACEHOLDER) if (use := pinned_use(line)) else line for line in lines]
    return sha256_of("".join(normalized).encode("utf-8"))


def repo_pins(content: bytes) -> dict[str, dict[str, str]]:
    """action -> {ref: trailing comment} for every pinned `uses:` in a workflow."""
    pins: dict[str, dict[str, str]] = {}
    for line in content.decode("utf-8").splitlines():
        if use := pinned_use(line):
            pins.setdefault(use["action"], {}).setdefault(use["ref"], use["comment"] or "")
    return pins


def with_repo_pins(plugin_content: bytes, pins: dict[str, dict[str, str]]) -> bytes:
    """The plugin's workflow with the repo's pin of each action the repo already pins once;
    an action new to the repo keeps the plugin's pin."""
    lines = []
    for line in plugin_content.decode("utf-8").splitlines(keepends=True):
        use = pinned_use(line)
        if use and use["action"] in pins:
            ((ref, comment),) = pins[use["action"]].items()
            line = repin(line, use, ref + comment)
        lines.append(line)
    return "".join(lines).encode("utf-8")


def updated_content(root: Path, asset: Asset) -> bytes:
    """What `update` writes for an outdated copy."""
    plugin_content = (PLUGIN_ROOT / asset.source).read_bytes()
    if not asset.pinned:
        return plugin_content
    return with_repo_pins(plugin_content, repo_pins((root / asset.target).read_bytes()))


def read_lock(root: Path) -> dict[str, LockRow]:
    """The lock's rows by path; none in a repo bootstrapped before the lock existed."""
    lock = root / LOCK
    if not lock.is_file():
        return {}
    lines = lock.read_text(encoding="utf-8").splitlines()
    if not lines or tuple(lines[0].split("\t")) != LOCK_HEADER:
        raise RepoProblem(f"{LOCK} line 1: expected the tab-separated header {' '.join(LOCK_HEADER)}.")
    rows: dict[str, LockRow] = {}
    for number, line in enumerate(lines[1:], start=2):
        fields = line.split("\t")
        if len(fields) != len(LOCK_HEADER):
            raise RepoProblem(f"{LOCK} line {number}: expected {len(LOCK_HEADER)} tab-separated fields.")
        row = LockRow(*fields)
        if not SHA256.fullmatch(row.sha256):
            raise RepoProblem(f"{LOCK} line {number}: field sha256 must be 64 lowercase hex characters.")
        if not PLUGIN_SHA.fullmatch(row.plugin_sha):
            raise RepoProblem(
                f"{LOCK} line {number}: field plugin_sha must be 7 to 40 lowercase hex characters."
            )
        if row.path in rows:
            raise RepoProblem(f"{LOCK} line {number}: field path repeats an earlier row.")
        rows[row.path] = row
    return rows


def write_lock(root: Path, rows: dict[str, LockRow]) -> None:
    lines = ["\t".join(LOCK_HEADER)]
    lines += ["\t".join(dataclasses.astuple(rows[path])) for path in sorted(rows)]
    overwrite_file(root, LOCK, ("\n".join(lines) + "\n").encode("utf-8"))


def lock_row_for(lock: dict[str, LockRow], asset: Asset) -> LockRow | None:
    row = lock.get(asset.target)
    return row if row is not None and row.source == asset.source else None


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


# --- catalog drift -----------------------------------------------------------------------

JOB_ROW = re.compile(r"\|\s*(\d+)\s*\|\s*`([\w-]+)`\s*\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|\s*")
QUESTION = re.compile(r"(\d+)\. \*\*([\w-]+)\*\* - ")
JOB_FIELDS = ("scanner", "output", "cooldown")


@dataclass(frozen=True)
class JobRow:
    index: int  # into Catalog.lines
    number: int
    fields: tuple[str, ...]  # JOB_FIELDS, stripped


@dataclass(frozen=True)
class Question:
    first: int  # index into Catalog.lines of "N. **job** - ..."
    last: int  # index of its last indented continuation line
    text: str  # without the number, whitespace collapsed


@dataclass(frozen=True)
class Catalog:
    lines: list[str]  # with their line endings
    rows: dict[str, JobRow]
    questions: dict[str, Question]


def parse_catalog(text: str, label: str) -> Catalog:
    """The job table and the numbered open questions of the `## Jobs` section."""
    lines = text.splitlines(keepends=True)
    bare = [line.rstrip("\r\n") for line in lines]
    start = next((i for i, line in enumerate(bare) if line == "## Jobs"), None)
    if start is None:
        raise CatalogUnreadable(f"{label}: no '## Jobs' section.")
    end = next((i for i in range(start + 1, len(bare)) if bare[i].startswith("## ")), len(bare))
    rows: dict[str, JobRow] = {}
    questions: dict[str, Question] = {}
    i = start + 1
    while i < end:
        if row := JOB_ROW.fullmatch(bare[i]):
            fields = tuple(row[group].strip() for group in (3, 4, 5))
            rows.setdefault(row[2], JobRow(i, int(row[1]), fields))
        elif item := QUESTION.match(bare[i]):
            last = i
            while last + 1 < end and bare[last + 1].startswith("   ") and bare[last + 1].strip():
                last += 1
            body = " ".join(bare[j] for j in range(i, last + 1)).split(" ", 1)[1]
            questions.setdefault(item[2], Question(i, last, " ".join(body.split())))
            i = last
        i += 1
    if not rows:
        raise CatalogUnreadable(f"{label}: no job table in the '## Jobs' section.")
    return Catalog(lines, rows, questions)


def template_catalog() -> Catalog:
    text = (PLUGIN_ROOT / CATALOG.source).read_text(encoding="utf-8")
    return parse_catalog(text, CATALOG.source)


def read_catalog(root: Path) -> str:
    path = root / CATALOG.target
    if not path.is_file():
        raise RepoProblem(f"{CATALOG.target} is missing: the repo is not bootstrapped yet.")
    return path.read_bytes().decode("utf-8")


def catalog_drift(root: Path) -> list[str]:
    """Template jobs missing from MAINTENANCE.md, and template jobs it states differently."""
    template = template_catalog()
    try:
        local = parse_catalog(read_catalog(root), CATALOG.target)
    except CatalogUnreadable as exc:
        return [f"catalog-unreadable {exc}"]
    findings = []
    for name, wanted in template.rows.items():
        row = local.rows.get(name)
        if row is None:
            findings.append(f"missing-job      {name}: not in {CATALOG.target}: `append-jobs` adds it")
            continue
        changed = [
            f"{field} {here} here, {there} in the template"
            for field, here, there in zip(JOB_FIELDS, row.fields, wanted.fields, strict=True)
            if here != there
        ]
        if changed:
            findings.append(f"changed-job      {name}: {', '.join(changed)}")
        wanted_question = template.questions.get(name)
        question = local.questions.get(name)
        if wanted_question and (question is None or question.text != wanted_question.text):
            findings.append(f"changed-question {name}: the open question differs from the template")
    return findings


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
            lock[asset.target] = LockRow(asset.target, asset.source, plugin_sha, fingerprint(asset, content))
        verb = "would copy" if dry_run else "copied"
        lines.append(f"{verb:<7} {asset.target} <- {asset.source}")
    if not dry_run:
        write_lock(repo.root, lock)
    lines.append(f"{'would write' if dry_run else 'wrote'} {LOCK}: {len(lock)} rows")
    return lines


def check_report(repo: Repo) -> list[str]:
    read_catalog(repo.root)  # a repo without the catalog is not bootstrapped: exit 3 first
    lock = read_lock(repo.root)
    lock_line = f"{len(lock)} rows" if (repo.root / LOCK).is_file() else "missing, no copy is locked"
    lines = [f"plugin    {PLUGIN_ROOT}", f"lock      {LOCK}: {lock_line}"]
    drift = asset_drift(repo, lock)
    lines += [f"{state:<9} {path} <- {source}: {STATES[state]}" for state, path, source in drift]
    catalog = catalog_drift(repo.root)
    lines += catalog or [f"catalog   {CATALOG.target} states the template's jobs as the template does"]
    appendable = sum(finding.startswith("missing-job") for finding in catalog)
    to_apply = sum(state in SAFE for state, _, _ in drift) + appendable
    to_report = sum(state in REPORTED for state, _, _ in drift) + len(catalog) - appendable
    lines.append(f"summary   {to_apply} for `update` or `append-jobs`, {to_report} to report")
    return lines


def update_assets(root: Path, plugin_sha: str, paths: list[str], dry_run: bool) -> list[str]:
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
            refusals.append(f"{path}: {state or 'no file'}; only outdated or unlocked copies are updated")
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
        lock[asset.target] = LockRow(asset.target, asset.source, plugin_sha, fingerprint(asset, content))
        verb = {"outdated": "replaced", "unlocked": "locked"}[state]
        lines.append(f"{'would be ' if dry_run else ''}{verb} {asset.target} <- {asset.source}")
    if not dry_run:
        write_lock(root, lock)
    return lines


def append_jobs(root: Path, dry_run: bool) -> list[str]:
    """Append each template job missing from MAINTENANCE.md: its table row, renumbered and
    with Last run `-`, and its open question. Every other line stays byte-identical."""
    local = parse_catalog(read_catalog(root), CATALOG.target)
    template = template_catalog()
    missing = [name for name in template.rows if name not in local.rows]
    if not missing:
        return [f"no template job is missing from {CATALOG.target}"]
    if not local.questions and any(name in template.questions for name in missing):
        raise CatalogUnreadable(
            f"{CATALOG.target}: no numbered open-question list in the '## Jobs' section."
        )
    number = max(row.number for row in local.rows.values())
    new_rows: list[str] = []
    new_questions: list[str] = []
    lines = []
    for name in missing:
        number += 1
        scanner, output, cooldown = template.rows[name].fields
        new_rows.append(f"| {number} | `{name}` | {scanner} | {output} | {cooldown} | - |\n")
        if question := template.questions.get(name):
            item = template.lines[question.first : question.last + 1]
            new_questions += [re.sub(r"^\d+\.", f"{number}.", item[0], count=1), *item[1:]]
        lines.append(f"{'would append' if dry_run else 'appended'} {name} as job {number}, Last run -")
    catalog = list(local.lines)
    insertions = [(max(row.index for row in local.rows.values()) + 1, new_rows)]
    if new_questions:
        insertions.append((max(q.last for q in local.questions.values()) + 1, new_questions))
    for at, new in sorted(insertions, key=lambda insertion: insertion[0], reverse=True):
        if not catalog[at - 1].endswith("\n"):
            catalog[at - 1] += "\n"
        catalog[at:at] = new
    refusals = write_refusals(root, [CATALOG.target])
    if refusals:
        raise Refused("\n".join(refusals))
    if not dry_run:
        overwrite_file(root, CATALOG.target, "".join(catalog).encode("utf-8"))
    return lines


def plugin_sha(value: str) -> str:
    if not PLUGIN_SHA.fullmatch(value):
        raise argparse.ArgumentTypeError(
            "expected the plugin's commit, 7 to 40 lowercase hex characters"
            " (the basename of ${CLAUDE_PLUGIN_ROOT})"
        )
    return value


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="maintenance-assets.py",
        description=__doc__.splitlines()[0].split(" - ", 1)[1],
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    verbs = ap.add_subparsers(dest="verb", required=True, metavar="VERB")
    dry_run = {"action": "store_true", "help": "print what would change, write nothing"}
    copy = verbs.add_parser("copy", help="bootstrap: copy the missing applicable assets, lock them")
    copy.add_argument("--ci", required=True, choices=CI_SYSTEMS)
    copy.add_argument("--plugin-sha", required=True, type=plugin_sha, metavar="SHA")
    copy.add_argument("--dry-run", **dry_run)
    check = verbs.add_parser("check", help="asset-drift, read-only: report copy and catalog drift")
    check.add_argument("--ci", required=True, choices=CI_SYSTEMS)
    update = verbs.add_parser("update", help="asset-drift: replace outdated copies, lock unlocked ones")
    update.add_argument("--plugin-sha", required=True, type=plugin_sha, metavar="SHA")
    update.add_argument("--dry-run", **dry_run)
    update.add_argument("paths", nargs="+", metavar="PATH", help="target paths as `check` prints them")
    append = verbs.add_parser("append-jobs", help="asset-drift: append missing template jobs")
    append.add_argument("--dry-run", **dry_run)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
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
