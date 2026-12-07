#!/usr/bin/env python3
"""maintenance-runs - which job is due, from one record file per run (#90).

Every maintenance run writes one record, maintenance/runs/<YYYY-MM-DD>-<job>.md, and edits
nothing else that runs share except the Backlog in MAINTENANCE.md, so open maintenance PRs
can conflict only there. What the catalog used to carry per run is derived here: each job's
last run is its newest record, its score is (today - last run) / cooldown with the cooldown
from the job table in MAINTENANCE.md, and the next job is the highest score >= 1, ties to
catalog order, a job never run first.
A job whose cooldown is `off` is retired (#147): listed, never selected.

  due      step 1 and 7 of the run: last run, due date and score per job, then the next job
  check-reports  list broken report references in run records, read-only
  record   step 5: write this run's record
  migrate  once per repo: turn MAINTENANCE.md's run history and Last run cells into
           records, then drop them and the status block

Records live on the default branch, so only merged runs count: run `due` on it. A job with
an open maintenance PR is passed with --skip; a PR closed unmerged leaves no record.

Runs from the plugin, never as a vendored copy, like maintenance-assets.py; its code is in
the maintenance_assets package next to this file (runs.py, migrate.py).

Exit codes: --help lists the ones this script uses (HELP_EPILOG below).
Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md
(repo fabiandistler/repo-maintenance).

Part of: plugin `repo-maintenance`, skill `maintenance-run` (steps 1, 5 and 7).
"""

from __future__ import annotations

import argparse
import datetime as dt
import math
import subprocess
import sys
from pathlib import Path

from maintenance_assets.asset_list import CATALOG
from maintenance_assets.catalog import parse_catalog, read_catalog
from maintenance_assets.errors import Refused, RepoProblem
from maintenance_assets.migrate import migrate
from maintenance_assets.runs import (
    NOT_JOBS,
    RUNS,
    JobDue,
    RunRecord,
    broken_report_references,
    due_table,
    next_job,
    read_records,
    render_record,
    unscored,
)
from maintenance_assets.safe_write import create_file, write_refusals

HELP_EPILOG = """\
Examples:
  python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-runs.py" due --skip doc-drift
  python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-runs.py" record --job deps-audit \\
    --output "report (3 findings)" --baseline "8/8 passed" \\
    --ref maintenance/deps-audit-2026-11-06 --report maintenance/reports/2026-11-06-deps-audit.md
  python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-runs.py" migrate --dry-run
Exit codes: 0 done (due: also when no job is due), 1 broken report references (check-reports),
  2 usage, 3 environment (no Git repo,
  MAINTENANCE.md missing or not migrated, malformed job table or run record),
  4 refused (record: exists, unknown job, symlinked path); nothing was written
"""


def repo_root() -> Path:
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RepoProblem("Not inside a Git repository: run from the target repo.")
    return Path(proc.stdout.strip())


def migrated_catalog(root: Path):
    catalog = parse_catalog(read_catalog(root), CATALOG.target)
    if catalog.has_last_run:
        raise RepoProblem(
            f"{CATALOG.target} still has the Last run column: run `migrate` first,"
            " as its own PR."
        )
    return catalog


def due_line(entry: JobDue) -> str:
    last = entry.last_run.isoformat() if entry.last_run else "-"
    if entry.retired:
        due_from = "-"
    else:
        due_from = entry.due_from.isoformat() if entry.due_from else "now"
    score = "inf" if math.isinf(entry.score) else f"{entry.score:.2f}"
    if entry.retired:
        state = "retired"
    elif entry.skipped:
        state = "skipped (open PR)"
    else:
        state = "due" if entry.due else "not due"
    cooldown = "off" if entry.retired else f"{entry.cooldown}d"
    return (
        f"{entry.job:<22} {cooldown:>4}  last {last:<10}  due from {due_from:<10}"
        f"  score {score:>5}  {state}"
    )


def due_report(root: Path, today: dt.date, skip: list[str]) -> list[str]:
    catalog = migrated_catalog(root)
    records = read_records(root)
    table = due_table(catalog, records, today, skip)
    lines = [f"runs      {RUNS}: {len(records)} records, today {today.isoformat()}"]
    # Branch names of open PRs come in unfiltered (maintenance/init-..., a retired job).
    lines += [
        f"skip      {job}: not in the job table, ignored"
        for job in sorted(set(skip) - set(catalog.rows))
    ]
    lines += [due_line(entry) for entry in table]
    lines += [
        f"unscored  {record.path}: job {record.job} is not in the job table"
        for record in unscored(catalog, records)
    ]
    chosen = next_job(table)
    if chosen is not None:
        score = "inf" if math.isinf(chosen.score) else f"{chosen.score:.2f}"
        lines.append(
            f"next      {chosen.job} (score {score}, cooldown {chosen.cooldown}d)"
        )
    else:
        waiting = [e for e in table if not e.skipped and e.due_from is not None]
        soonest = min(waiting, key=lambda e: e.due_from or today, default=None)
        after = f"; earliest {soonest.job} from {soonest.due_from}" if soonest else ""
        lines.append(f"next      none: no job is due{after}")
    return lines


def write_record(root: Path, record: RunRecord) -> list[str]:
    catalog = migrated_catalog(root)
    if record.job not in catalog.rows and record.job not in NOT_JOBS:
        raise Refused(f"--job {record.job}: not in the job table of {CATALOG.target}")
    refusals = write_refusals(root, [record.path])
    if (root / record.path).exists() or (root / record.path).is_symlink():
        refusals.append(f"{record.path}: exists; one record per job and day")
    if refusals:
        raise Refused("\n".join(refusals))
    create_file(root, record.path, render_record(record).encode("utf-8"), False)
    return [f"wrote {record.path}"]


def date_arg(value: str) -> dt.date:
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError("expected YYYY-MM-DD") from None


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="maintenance-runs.py",
        description=(__doc__ or "").splitlines()[0].split(" - ", 1)[1],
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    verbs = ap.add_subparsers(dest="verb", required=True, metavar="VERB")
    due = verbs.add_parser("due", help="score per job and the next job, read-only")
    due.add_argument(
        "--skip",
        nargs="+",
        default=[],
        metavar="JOB",
        help="jobs with an open maintenance PR",
    )
    due.add_argument("--today", type=date_arg, default=None, metavar="YYYY-MM-DD")
    verbs.add_parser(
        "check-reports",
        help="list broken report references, read-only",
        description="Check repository-relative report paths. Exit 1 for broken references.",
    )
    rec = verbs.add_parser("record", help="write this run's record")
    rec.add_argument("--job", required=True)
    rec.add_argument("--output", required=True, help='e.g. "PR", "report (2 findings)"')
    rec.add_argument(
        "--baseline",
        required=True,
        help='the baseline summary, e.g. "8/8 passed" (free text)',
    )
    rec.add_argument("--ref", required=True, help="the run's branch or PR URL")
    rec.add_argument(
        "--report", default=None, help="the report file, if the run wrote one"
    )
    rec.add_argument("--date", type=date_arg, default=None, metavar="YYYY-MM-DD")
    mig = verbs.add_parser("migrate", help="once: run history and Last run -> records")
    mig.add_argument(
        "--dry-run", action="store_true", help="print what would change, write nothing"
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    today = dt.date.today()
    try:
        root = repo_root()
        if args.verb == "due":
            lines = due_report(root, args.today or today, args.skip)
        elif args.verb == "check-reports":
            findings = broken_report_references(root)
            if findings:
                print("\n".join(findings))
                return 1
            lines = ["All explicit report references resolve to repository files."]
        elif args.verb == "record":
            record = RunRecord(
                args.date or today,
                args.job,
                args.output,
                args.baseline,
                args.ref,
                args.report,
            )
            lines = write_record(root, record)
        else:
            lines = migrate(root, args.dry_run)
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
