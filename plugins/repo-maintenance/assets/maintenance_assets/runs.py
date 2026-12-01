"""The run records under maintenance/runs/ (#90): one file per run, the single source for
when a job last ran. Every value MAINTENANCE.md used to carry per run - Last run, the
status block, the run history - is derived from these files, so no run edits a file another
open run edits too.

A record is a short Markdown list, named `<YYYY-MM-DD>-<job>.md`:

  # Run 2026-11-06 deps-audit

  - date: 2026-11-06
  - job: deps-audit
  - output: report (3 findings)
  - baseline: 8/8 passed
  - ref: maintenance/deps-audit-2026-11-06
  - report: maintenance/reports/2026-11-06-deps-audit.md

The records live on the default branch, so only merged runs count: a run's record arrives
with its PR, an open PR is skipped by the open-PR check instead, and a PR closed without
merging leaves no record, so its job is due again.
"""

from __future__ import annotations

import datetime as dt
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from maintenance_assets.catalog import Catalog
from maintenance_assets.errors import RepoProblem

RUNS = "maintenance/runs"
# Runs that are not catalog jobs: the bootstrap row of a migrated run history.
NOT_JOBS = ("init",)
FIELDS = ("date", "job", "output", "baseline", "ref", "report")
REQUIRED = ("date", "job", "output", "baseline", "ref")
NAME = re.compile(r"(\d{4}-\d{2}-\d{2})-([\w-]+)\.md")
FIELD_LINE = re.compile(r"- (\w+): (.*)")
COOLDOWN = re.compile(r"(\d+)d")


@dataclass(frozen=True)
class RunRecord:
    date: dt.date
    job: str
    output: str
    baseline: str
    ref: str
    report: str | None = None

    @property
    def path(self) -> str:
        return record_path(self.date, self.job)


def record_path(date: dt.date, job: str) -> str:
    return f"{RUNS}/{date.isoformat()}-{job}.md"


def render_record(record: RunRecord) -> str:
    lines = [f"# Run {record.date.isoformat()} {record.job}", ""]
    for field in FIELDS:
        value = getattr(record, field)
        if value is not None:
            text = (
                value.isoformat()
                if isinstance(value, dt.date)
                else " ".join(value.split())
            )
            lines.append(f"- {field}: {text}")
    return "\n".join(lines) + "\n"


def parse_date(value: str, label: str) -> dt.date:
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise RepoProblem(f"{label}: '{value}' is not a YYYY-MM-DD date.") from None


def parse_record(text: str, label: str) -> RunRecord:
    """A record's fields; the file name must agree with its date and job."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if line == "- report:":
            values.setdefault("report", "")
            continue
        match = FIELD_LINE.fullmatch(line)
        if match and match[1] in FIELDS:
            values.setdefault(match[1], match[2].strip())
    missing = [field for field in REQUIRED if not values.get(field)]
    if missing:
        raise RepoProblem(f"{label}: missing field(s) {', '.join(missing)}.")
    record = RunRecord(
        date=parse_date(values["date"], f"{label} field date"),
        job=values["job"],
        output=values["output"],
        baseline=values["baseline"],
        ref=values["ref"],
        report=values.get("report"),
    )
    if Path(label).name != Path(record.path).name:
        raise RepoProblem(f"{label}: date and job say the file is {record.path}.")
    return record


def read_records(root: Path) -> list[RunRecord]:
    """Every record under maintenance/runs/; none before the first run."""
    directory = root / RUNS
    if not directory.is_dir():
        return []
    records = []
    for path in sorted(directory.iterdir()):
        if path.name.startswith(".") or path.suffix != ".md":
            continue
        label = f"{RUNS}/{path.name}"
        if not NAME.fullmatch(path.name):
            raise RepoProblem(f"{label}: expected the name <YYYY-MM-DD>-<job>.md.")
        records.append(parse_record(path.read_text(encoding="utf-8"), label))
    return records


def broken_report_references(root: Path) -> list[str]:
    """Find explicit report paths that do not name a file in the target repository."""
    findings = []
    for record in read_records(root):
        if record.report is None:
            continue
        report = Path(record.report)
        target = root / report
        if (
            report.is_absolute()
            or not target.is_file()
            or not target.resolve().is_relative_to(root)
        ):
            label = record.report or "(empty report field)"
            findings.append(f"{record.path}: missing or invalid report file: {label}")
    return findings


def cooldown_days(value: str, job: str) -> int:
    match = COOLDOWN.fullmatch(value)
    if not match or int(match[1]) == 0:
        raise RepoProblem(
            f"MAINTENANCE.md job {job}: cooldown '{value}' is not <days>d or off."
        )
    return int(match[1])


@dataclass(frozen=True)
class JobDue:
    job: str
    cooldown: int
    last_run: dt.date | None
    score: float  # math.inf for a job never run, 0 for a retired one
    skipped: bool
    retired: bool = False  # cooldown `off` in the job table (#147); cooldown is then 0

    @property
    def due_from(self) -> dt.date | None:
        if self.retired or self.last_run is None:
            return None
        return self.last_run + dt.timedelta(days=self.cooldown)

    @property
    def due(self) -> bool:
        return not self.retired and not self.skipped and self.score >= 1


def due_table(
    catalog: Catalog, records: Iterable[RunRecord], today: dt.date, skip: Iterable[str]
) -> list[JobDue]:
    """One entry per job, in catalog order: score = (today - last_run) / cooldown. A
    retired job (cooldown `off`) gets score 0 and is never due."""
    last: dict[str, dt.date] = {}
    for record in records:
        if record.job not in last or record.date > last[record.job]:
            last[record.job] = record.date
    skipped = set(skip)
    table = []
    for job, row in sorted(catalog.rows.items(), key=lambda item: item[1].index):
        if row.retired:
            table.append(JobDue(job, 0, last.get(job), 0.0, job in skipped, True))
            continue
        days = cooldown_days(row.fields[2], job)
        last_run = last.get(job)
        score = math.inf if last_run is None else (today - last_run).days / days
        table.append(JobDue(job, days, last_run, score, job in skipped))
    return table


def next_job(table: list[JobDue]) -> JobDue | None:
    """The highest score among due jobs; ties go to catalog order (the first one)."""
    best = None
    for entry in table:
        if entry.due and (best is None or entry.score > best.score):
            best = entry
    return best


def unscored(catalog: Catalog, records: Iterable[RunRecord]) -> list[RunRecord]:
    """Records of a job the table does not have (a retired job, a typo), runs excluded."""
    return [r for r in records if r.job not in catalog.rows and r.job not in NOT_JOBS]
