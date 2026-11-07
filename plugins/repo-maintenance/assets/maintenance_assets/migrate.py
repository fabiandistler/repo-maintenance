"""The one-time move of a catalog from per-run fields in MAINTENANCE.md to run records
(#90). Each row of the run history becomes a record, and so does every Last run date the
history lacks, so no date is lost. MAINTENANCE.md then loses the status block, the Last run
column and the run history; every other line stays byte-identical.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from pathlib import Path

from maintenance_assets.asset_list import CATALOG
from maintenance_assets.catalog import Catalog, parse_catalog, read_catalog
from maintenance_assets.errors import Refused, RepoProblem
from maintenance_assets.runs import RunRecord, parse_date, render_record
from maintenance_assets.safe_write import create_file, overwrite_file, write_refusals

HISTORY = "## Run history"
STATUS = "## Status"
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# `deps-audit`, or the bootstrap row's *(bootstrap)*
BOOTSTRAP = re.compile(r"\*?\(bootstrap\)\*?")
UNSET = "-"


@dataclass(frozen=True)
class Plan:
    records: list[RunRecord]
    catalog: str  # MAINTENANCE.md after the migration


def section(lines: list[str], heading: str) -> tuple[int, int] | None:
    """[start, end) of the section under `heading`, up to the next `## ` heading."""
    bare = [line.rstrip("\r\n") for line in lines]
    start = next((i for i, line in enumerate(bare) if line == heading), None)
    if start is None:
        return None
    end = next(
        (i for i in range(start + 1, len(bare)) if bare[i].startswith("## ")), len(bare)
    )
    return start, end


def cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def history_records(lines: list[str], root: Path) -> list[RunRecord]:
    span = section(lines, HISTORY)
    if span is None:
        return []
    records = []
    for number in range(span[0] + 1, span[1]):
        line = lines[number]
        if not line.lstrip().startswith("|"):
            continue
        row = cells(line)
        if row[0] in ("Date", UNSET) or set(row[0]) <= set("-: "):
            continue  # header, separator, the template's empty row
        label = f"{CATALOG.target} line {number + 1}"
        if len(row) != 4 or not DATE.fullmatch(row[0]):
            raise RepoProblem(f"{label}: expected | YYYY-MM-DD | job | output | PR |.")
        job = "init" if BOOTSTRAP.fullmatch(row[1]) else row[1].strip("`")
        records.append(
            make_record(root, parse_date(row[0], label), job, row[2], row[3])
        )
    return records


def make_record(
    root: Path, date: dt.date, job: str, output: str, ref: str
) -> RunRecord:
    report = f"maintenance/reports/{date.isoformat()}-{job}.md"
    return RunRecord(
        date=date,
        job=job,
        output=output or UNSET,
        baseline=UNSET,  # the old catalog kept only the latest baseline, not one per run
        ref=ref or UNSET,
        report=report if (root / report).is_file() else None,
    )


def last_run_records(
    catalog: Catalog, known: set[tuple[str, str]], root: Path
) -> list[RunRecord]:
    """A record for each Last run date the history has no row for."""
    records = []
    for job, row in catalog.rows.items():
        if row.last_run in (None, UNSET, ""):
            continue
        label = f"{CATALOG.target} line {row.index + 1}, job {job}"
        date = parse_date(row.last_run or "", label)
        if (date.isoformat(), job) not in known:
            records.append(make_record(root, date, job, UNSET, UNSET))
    return records


def without_last_run_column(lines: list[str], catalog: Catalog) -> list[str]:
    span = section(lines, "## Jobs")
    assert span is not None  # parse_catalog found it
    first_row = min(row.index for row in catalog.rows.values())
    if first_row < 2 or cells(lines[first_row - 2])[-1] != "Last run":
        raise RepoProblem(
            f"{CATALOG.target} line {first_row - 1}: expected the job table header"
            " ending in | Last run |."
        )
    out = list(lines)
    for i in (
        first_row - 2,
        first_row - 1,
        *(row.index for row in catalog.rows.values()),
    ):
        line = out[i]
        ending = line[len(line.rstrip("\r\n")) :]
        body = line.rstrip("\r\n").rstrip()
        out[i] = body[: body.rstrip("|").rfind("|") + 1] + ending
    return out


def plan(root: Path) -> Plan | None:
    """What `migrate` writes; None for a catalog that has nothing to migrate."""
    text = read_catalog(root)
    catalog = parse_catalog(text, CATALOG.target)
    lines = list(catalog.lines)
    if not (catalog.has_last_run or section(lines, HISTORY) or section(lines, STATUS)):
        return None
    records = history_records(lines, root)
    seen: dict[tuple[str, str], RunRecord] = {}
    for record in records:
        key = (record.date.isoformat(), record.job)
        if key in seen:
            raise RepoProblem(
                f"{CATALOG.target}: two history rows for {record.job} on {key[0]};"
                " merge them by hand, a record holds one run."
            )
        seen[key] = record
    records += last_run_records(catalog, set(seen), root)
    if catalog.has_last_run:
        lines = without_last_run_column(lines, catalog)
    for heading in (HISTORY, STATUS):  # history first: it comes later in the file
        if span := section(lines, heading):
            del lines[span[0] : span[1]]
    text = (
        "".join(lines).rstrip("\r\n") + "\n"
    )  # a removed last section leaves blank lines
    return Plan(sorted(records, key=lambda r: (r.date, r.job)), text)


def migrate(root: Path, dry_run: bool) -> list[str]:
    """Write the records and the slimmed MAINTENANCE.md; all or nothing."""
    planned = plan(root)
    if planned is None:
        return [f"{CATALOG.target} has no per-run fields left: nothing to migrate"]
    paths = [record.path for record in planned.records]
    refusals = write_refusals(root, [*paths, CATALOG.target])
    refusals += [
        f"{path}: exists; not overwriting a run record"
        for path in paths
        if (root / path).exists() or (root / path).is_symlink()
    ]
    if refusals:
        raise Refused("\n".join(refusals))
    verb = "would write" if dry_run else "wrote"
    lines = [f"{verb} {path}" for path in paths]
    if not dry_run:
        for record in planned.records:
            create_file(root, record.path, render_record(record).encode("utf-8"), False)
        overwrite_file(root, CATALOG.target, planned.catalog.encode("utf-8"))
    lines.append(
        f"{verb} {CATALOG.target} without the status block, Last run column and run history"
    )
    return lines
