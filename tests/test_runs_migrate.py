"""Offline tests for maintenance-runs.py migrate (#90): an old catalog's run history and
Last run cells become run records, and MAINTENANCE.md keeps only the catalog.

Run: python3 -m unittest tests/test_runs_migrate.py
"""

from __future__ import annotations

import unittest

from tests.asset_support import TEMPLATE
from tests.test_assets_catalog import with_last_run_column
from tests.test_runs_due import RunsRepo, run_runs

STATUS = """## Status

| Field | Value |
|---|---|
| Last run | 2026-10-31 |
| Next due job | `error-edges` |

"""
HISTORY = """## Run history

| Date | Job | Output | PR |
|---|---|---|---|
| 2026-10-08 | *(bootstrap)* | catalog + scanner | maintenance/init-2026-10-08 |
| 2026-10-08 | `deps-audit` | report | maintenance/deps-audit-2026-10-08 |
| 2026-10-31 | `doc-drift` | PR (5 doc fixes) | maintenance/doc-drift-2026-10-31 |

"""


def old_catalog(new: str) -> str:
    """The new template as a catalog from before the run records looked."""
    text = with_last_run_column(new)
    text = text.replace("| 7d | - |", "| 7d | 2026-10-08 |", 1)  # deps-audit
    text = text.replace("| PR | 14d | - |", "| PR | 14d | 2026-10-31 |", 1)  # doc-drift
    # error-edges ran, but the history lost its row: the cell alone keeps the date.
    text = text.replace("| Report | 14d | - |", "| Report | 14d | 2026-10-18 |", 1)
    text = text.replace("## Rules\n", STATUS + "## Rules\n", 1)
    return text.replace("## Runs\n", HISTORY + "## Runs\n", 1)


class Migrate(RunsRepo):
    def setUp(self):
        super().setUp()
        self.new = TEMPLATE.read_text(encoding="utf-8")
        self.old = old_catalog(self.new)
        self.assertNotEqual(self.old, self.new)
        (self.repo / "MAINTENANCE.md").write_text(self.old, encoding="utf-8")

    def test_history_and_cells_become_records_and_the_catalog_matches_the_template(
        self,
    ):
        reports = self.repo / "maintenance/reports"
        reports.mkdir(parents=True)
        (reports / "2026-10-08-deps-audit.md").write_text("report\n", encoding="utf-8")
        out = self.runs("migrate")
        runs = self.repo / "maintenance/runs"
        self.assertEqual(
            sorted(p.name for p in runs.iterdir()),
            [
                "2026-10-08-deps-audit.md",
                "2026-10-08-init.md",
                "2026-10-18-error-edges.md",
                "2026-10-31-doc-drift.md",
            ],
        )
        self.assertIn("wrote MAINTENANCE.md without the status block", out)
        self.assertEqual((self.repo / "MAINTENANCE.md").read_text("utf-8"), self.new)
        deps = (runs / "2026-10-08-deps-audit.md").read_text("utf-8")
        self.assertIn(
            "- output: report\n- baseline: -\n- ref: maintenance/deps-audit-2026-10-08\n"
            "- report: maintenance/reports/2026-10-08-deps-audit.md\n",
            deps,
        )
        self.assertIn(
            "- output: PR (5 doc fixes)",
            (runs / "2026-10-31-doc-drift.md").read_text("utf-8"),
        )
        self.assertIn(
            "- output: -\n", (runs / "2026-10-18-error-edges.md").read_text("utf-8")
        )
        # The migrated repo scores from the records.
        due = self.runs("due", "--today", "2026-11-08")
        self.assertIn(
            "last 2026-10-18",
            next(l for l in due.splitlines() if l.startswith("error-edges")),
        )

    def test_a_second_run_has_nothing_to_migrate(self):
        self.runs("migrate")
        self.assertIn("nothing to migrate", self.runs("migrate"))

    def test_dry_run_writes_nothing(self):
        out = self.runs("migrate", "--dry-run")
        self.assertIn("would write maintenance/runs/2026-10-08-init.md", out)
        self.assertFalse((self.repo / "maintenance/runs").exists())
        self.assertEqual((self.repo / "MAINTENANCE.md").read_text("utf-8"), self.old)

    def test_an_existing_record_is_refused_and_nothing_is_written(self):
        runs = self.repo / "maintenance/runs"
        runs.mkdir(parents=True)
        (runs / "2026-10-31-doc-drift.md").write_text("mine\n", encoding="utf-8")
        proc = run_runs(self.repo, "migrate")
        self.assertEqual(proc.returncode, 4)
        self.assertIn("2026-10-31-doc-drift.md: exists", proc.stderr)
        self.assertEqual(
            sorted(p.name for p in runs.iterdir()), ["2026-10-31-doc-drift.md"]
        )
        self.assertEqual((self.repo / "MAINTENANCE.md").read_text("utf-8"), self.old)

    def test_two_history_rows_for_one_job_and_day_exit_3(self):
        row = "| 2026-10-08 | `deps-audit` | report | maintenance/deps-audit-2026-10-08 |\n"
        (self.repo / "MAINTENANCE.md").write_text(
            self.old.replace(row, row + row), "utf-8"
        )
        proc = run_runs(self.repo, "migrate")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("two history rows for deps-audit on 2026-10-08", proc.stderr)

    def test_an_unreadable_history_row_exits_3_instead_of_losing_it(self):
        row = "| 2026-10-08 | `deps-audit` | report | maintenance/deps-audit-2026-10-08 |\n"
        (self.repo / "MAINTENANCE.md").write_text(
            self.old.replace(row, row.replace("2026-10-08 |", "Oct 8 |", 1)), "utf-8"
        )
        proc = run_runs(self.repo, "migrate")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("expected | YYYY-MM-DD | job | output | PR |", proc.stderr)


if __name__ == "__main__":
    unittest.main()
