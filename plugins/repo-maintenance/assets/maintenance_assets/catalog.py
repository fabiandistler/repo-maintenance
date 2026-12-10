"""MAINTENANCE.md as the catalog drift sees it: the job table and the numbered open
questions of its `## Jobs` section, compared with the plugin's template, and `append-jobs`,
which adds the template jobs the repo is missing.

A row with the cooldown `off` is a retired job (#147): the repo keeps the row so the job
is not missing, `maintenance-runs.py due` never selects it, and the drift check does not
report how its row or question differ from the template."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from maintenance_assets.asset_list import CATALOG, Plugin
from maintenance_assets.errors import CatalogUnreadable, Refused, RepoProblem
from maintenance_assets.safe_write import overwrite_file, write_refusals

# | # | Job | Scanner | Output | Cooldown |, and in catalogs from before the run records
# (#90) a sixth cell, Last run, which only `maintenance-runs.py migrate` still reads.
JOB_ROW = re.compile(
    r"\|\s*(\d+)\s*\|\s*`([\w-]+)`\s*\|([^|]*)\|([^|]*)\|([^|]*)\|(?:([^|]*)\|)?\s*"
)
QUESTION = re.compile(r"(\d+)\. \*\*([\w-]+)\*\* - ")
JOB_FIELDS = ("scanner", "output", "cooldown")
RETIRED = "off"  # the cooldown cell of a retired job


@dataclass(frozen=True)
class JobRow:
    index: int  # into Catalog.lines
    number: int
    fields: tuple[str, ...]  # JOB_FIELDS, stripped
    last_run: str | None = None  # the old Last run cell, stripped; None without one

    @property
    def retired(self) -> bool:
        """Cooldown `off`: kept in the table so `asset-drift` does not re-add it, never due."""
        return self.fields[2] == RETIRED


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

    @property
    def has_last_run(self) -> bool:
        """The job table still has the Last run column (not migrated to run records)."""
        return any(row.last_run is not None for row in self.rows.values())


def parse_catalog(text: str, label: str) -> Catalog:
    """The job table and the numbered open questions of the `## Jobs` section."""
    lines = text.splitlines(keepends=True)
    bare = [line.rstrip("\r\n") for line in lines]
    span = section(lines, "## Jobs")
    if span is None:
        raise CatalogUnreadable(f"{label}: no '## Jobs' section.")
    start, end = span
    rows: dict[str, JobRow] = {}
    questions: dict[str, Question] = {}
    i = start + 1
    while i < end:
        if row := JOB_ROW.fullmatch(bare[i]):
            fields = tuple(row[group].strip() for group in (3, 4, 5))
            last_run = row[6].strip() if row[6] is not None else None
            rows.setdefault(row[2], JobRow(i, int(row[1]), fields, last_run))
        elif item := QUESTION.match(bare[i]):
            last = i
            while (
                last + 1 < end
                and bare[last + 1].startswith("   ")
                and bare[last + 1].strip()
            ):
                last += 1
            body = " ".join(bare[j] for j in range(i, last + 1)).split(" ", 1)[1]
            questions.setdefault(item[2], Question(i, last, " ".join(body.split())))
            i = last
        i += 1
    if not rows:
        raise CatalogUnreadable(f"{label}: no job table in the '## Jobs' section.")
    return Catalog(lines, rows, questions)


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


def template_catalog(plugin: Plugin) -> Catalog:
    text = (plugin.root / CATALOG.source).read_text(encoding="utf-8")
    return parse_catalog(text, CATALOG.source)


def read_catalog(root: Path) -> str:
    path = root / CATALOG.target
    if not path.is_file():
        raise RepoProblem(
            f"{CATALOG.target} is missing: the repo is not bootstrapped yet."
        )
    return path.read_bytes().decode("utf-8")


def catalog_drift(root: Path, plugin: Plugin) -> list[str]:
    """Template jobs missing from MAINTENANCE.md, and template jobs it states differently;
    a job it retired (cooldown `off`) is neither."""
    template = template_catalog(plugin)
    try:
        local = parse_catalog(read_catalog(root), CATALOG.target)
    except CatalogUnreadable as exc:
        return [f"catalog-unreadable {exc}"]
    findings = []
    for name, wanted in template.rows.items():
        row = local.rows.get(name)
        if row is None:
            findings.append(
                f"missing-job      {name}: not in {CATALOG.target}: `append-jobs` adds it"
            )
            continue
        if row.retired:
            continue  # retired here on purpose: neither missing nor drift
        changed = [
            f"{field} {here} here, {there} in the template"
            for field, here, there in zip(
                JOB_FIELDS, row.fields, wanted.fields, strict=True
            )
            if here != there
        ]
        if changed:
            findings.append(f"changed-job      {name}: {', '.join(changed)}")
        wanted_question = template.questions.get(name)
        question = local.questions.get(name)
        if wanted_question and (
            question is None or question.text != wanted_question.text
        ):
            findings.append(
                f"changed-question {name}: the open question differs from the template"
            )
    return findings


def append_jobs(root: Path, plugin: Plugin, dry_run: bool) -> list[str]:
    """Append each template job missing from MAINTENANCE.md: its table row, renumbered, and
    its open question. A table that still has the Last run column gets `-` there. A retired
    job keeps its row, so it is not missing and never re-added. Every other line stays
    byte-identical."""
    local = parse_catalog(read_catalog(root), CATALOG.target)
    template = template_catalog(plugin)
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
        last_run_cell = " - |" if local.has_last_run else ""
        new_rows.append(
            f"| {number} | `{name}` | {scanner} | {output} | {cooldown} |{last_run_cell}\n"
        )
        if question := template.questions.get(name):
            item = template.lines[question.first : question.last + 1]
            new_questions += [
                re.sub(r"^\d+\.", f"{number}.", item[0], count=1),
                *item[1:],
            ]
        lines.append(
            f"{'would append' if dry_run else 'appended'} {name} as job {number}"
            + (", Last run -" if local.has_last_run else "")
        )
    catalog = list(local.lines)
    insertions = [(max(row.index for row in local.rows.values()) + 1, new_rows)]
    if new_questions:
        insertions.append(
            (max(q.last for q in local.questions.values()) + 1, new_questions)
        )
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
