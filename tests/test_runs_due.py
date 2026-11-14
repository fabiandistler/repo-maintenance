"""Offline tests for maintenance-runs.py: `due` and `record` (#90).

The score per job comes from the run records under maintenance/runs/ and the cooldowns in
MAINTENANCE.md: a job never run first, the highest score wins, ties go to catalog order.

Run: python3 -m unittest tests/test_runs_due.py
"""

from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

from tests.asset_support import SCRIPT, TEMPLATE, TempRepo

RUNS_SCRIPT = SCRIPT.parent / "maintenance-runs.py"
TODAY = "2026-11-08"


def run_runs(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RUNS_SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


class RunsRepo(TempRepo):
    """A repo with the template catalog (5 columns) and no runs yet."""

    def setUp(self):
        super().setUp()
        (self.repo / "MAINTENANCE.md").write_text(
            TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8"
        )

    def runs(self, *args: str) -> str:
        proc = run_runs(self.repo, *args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def record(self, date: str, job: str) -> None:
        self.runs(
            "record",
            "--job",
            job,
            "--output",
            "PR",
            "--baseline",
            "green",
            "--ref",
            f"maintenance/{job}-{date}",
            "--date",
            date,
        )

    def due(self, *skip: str) -> dict[str, str]:
        """job -> its due line, plus "next" -> the next line."""
        args = ["due", "--today", TODAY] + (["--skip", *skip] if skip else [])
        lines = self.runs(*args).splitlines()
        table = {
            line.split()[0]: line for line in lines if not line.startswith("runs ")
        }
        return table


class Due(RunsRepo):
    def test_no_runs_dir_every_job_never_ran_first_in_catalog_order(self):
        table = self.due()
        self.assertIn("last -", table["doc-drift"])
        self.assertIn("score   inf  due", table["doc-drift"])
        self.assertIn("next      deps-audit (score inf, cooldown 7d)", table["next"])

    def test_an_empty_runs_dir_is_the_same_as_none(self):
        (self.repo / "maintenance/runs").mkdir(parents=True)
        self.assertIn("deps-audit (score inf", self.due()["next"])

    def test_score_is_days_since_last_run_over_cooldown(self):
        self.record("2026-11-01", "deps-audit")  # 7 / 7
        table = self.due()
        self.assertIn(
            "last 2026-11-01  due from 2026-11-08  score  1.00  due",
            table["deps-audit"],
        )

    def test_the_highest_score_wins_and_never_run_beats_any_score(self):
        for job in (
            "doc-drift",
            "dead-exports",
            "error-edges",
            "test-flakiness",
            "perf-quickwins",
            "semantic-duplication",
            "asset-drift",
        ):
            self.record("2026-11-07", job)
        self.record("2026-10-11", "deps-audit")  # 28 / 7 = 4.00
        self.assertIn("next      deps-audit (score 4.00", self.due()["next"])
        self.record("2026-10-10", "doc-drift")  # older record: the newest one counts
        self.assertIn("score  0.07  not due", self.due()["doc-drift"])

    def test_ties_go_to_catalog_order(self):
        for job in (
            "deps-audit",
            "test-flakiness",
            "perf-quickwins",
            "semantic-duplication",
            "asset-drift",
        ):
            self.record("2026-11-07", job)
        for job in ("dead-exports", "doc-drift", "error-edges"):  # 14 / 14 each
            self.record("2026-10-25", job)
        self.assertIn("next      doc-drift (score 1.00", self.due()["next"])

    def test_a_skipped_job_is_never_next(self):
        self.assertIn("skipped (open PR)", self.due("deps-audit")["deps-audit"])
        self.assertIn("next      doc-drift", self.due("deps-audit")["next"])

    def test_no_job_due_names_the_earliest(self):
        for job in (
            "deps-audit",
            "doc-drift",
            "dead-exports",
            "error-edges",
            "test-flakiness",
            "perf-quickwins",
            "semantic-duplication",
            "asset-drift",
        ):
            self.record("2026-11-07", job)
        self.assertEqual(
            "next      none: no job is due; earliest deps-audit from 2026-11-14",
            self.due()["next"],
        )

    def test_records_of_jobs_outside_the_table_are_named_init_is_not(self):
        self.record("2026-10-01", "init")
        runs = self.repo / "maintenance/runs"
        (runs / "2026-10-02-old-job.md").write_text(
            "- date: 2026-10-02\n- job: old-job\n- output: PR\n- baseline: -\n- ref: -\n",
            encoding="utf-8",
        )
        out = self.runs("due", "--today", TODAY)
        self.assertIn("unscored  maintenance/runs/2026-10-02-old-job.md", out)
        self.assertNotIn("init", out)


class Retired(RunsRepo):
    """A job with cooldown `off` is retired (#147): listed, never selected."""

    def retire(self, *jobs: str) -> None:
        catalog = self.repo / "MAINTENANCE.md"
        text = catalog.read_text(encoding="utf-8")
        for job in jobs:
            text, count = re.subn(
                rf"^(\| \d+ \| `{job}` \|.*\|) \d+d \|$",
                r"\1 off |",
                text,
                flags=re.MULTILINE,
            )
            self.assertEqual(count, 1, job)
        catalog.write_text(text, encoding="utf-8")

    def test_a_retired_job_never_run_is_not_next(self):
        self.retire("deps-audit")
        table = self.due()
        self.assertRegex(
            table["deps-audit"], r"^deps-audit\s+off  last -\s+due from -\s.*retired$"
        )
        self.assertIn("next      doc-drift (score inf", table["next"])

    def test_a_long_overdue_retired_job_is_never_due(self):
        self.record("2026-01-01", "dead-exports")
        for job in ("deps-audit", "doc-drift", "error-edges", "test-flakiness"):
            self.record("2026-11-07", job)
        for job in ("perf-quickwins", "semantic-duplication", "asset-drift"):
            self.record("2026-11-07", job)
        self.retire("dead-exports")
        table = self.due()
        self.assertIn("last 2026-01-01  due from -  ", table["dead-exports"])
        self.assertIn("score  0.00  retired", table["dead-exports"])
        self.assertEqual(
            "next      none: no job is due; earliest deps-audit from 2026-11-14",
            table["next"],
        )

    def test_a_retired_job_is_retired_even_when_skipped(self):
        self.retire("deps-audit")
        self.assertTrue(self.due("deps-audit")["deps-audit"].endswith("retired"))

    def test_a_cooldown_neither_days_nor_off_exits_3(self):
        catalog = self.repo / "MAINTENANCE.md"
        text = catalog.read_text(encoding="utf-8").replace("| 7d |", "| never |", 1)
        catalog.write_text(text, encoding="utf-8")
        proc = run_runs(self.repo, "due")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("cooldown 'never' is not <days>d or off", proc.stderr)


class Refusals(RunsRepo):
    def test_a_record_whose_name_disagrees_with_its_fields_exits_3(self):
        runs = self.repo / "maintenance/runs"
        runs.mkdir(parents=True)
        (runs / "2026-10-02-doc-drift.md").write_text(
            "- date: 2026-10-03\n- job: doc-drift\n- output: PR\n- baseline: -\n- ref: -\n",
            encoding="utf-8",
        )
        proc = run_runs(self.repo, "due")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("2026-10-02-doc-drift.md: date and job say", proc.stderr)

    def test_a_record_missing_a_field_exits_3(self):
        runs = self.repo / "maintenance/runs"
        runs.mkdir(parents=True)
        (runs / "2026-10-02-doc-drift.md").write_text(
            "- date: 2026-10-02\n- job: doc-drift\n", encoding="utf-8"
        )
        proc = run_runs(self.repo, "due")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("missing field(s) output, baseline, ref", proc.stderr)

    def test_an_unmigrated_catalog_exits_3(self):
        text = TEMPLATE.read_text(encoding="utf-8").replace(
            "| Cooldown |\n", "| Cooldown | Last run |\n"
        )
        text = text.replace("| 7d |\n", "| 7d | - |\n", 1)
        (self.repo / "MAINTENANCE.md").write_text(text, encoding="utf-8")
        proc = run_runs(self.repo, "due")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("run `migrate` first", proc.stderr)

    def test_an_unknown_skip_is_ignored_an_unknown_record_job_exits_4(self):
        out = self.runs("due", "--skip", "init", "--today", TODAY)
        self.assertIn("skip      init: not in the job table, ignored", out)
        self.assertIn("next      deps-audit", out)
        proc = run_runs(
            self.repo,
            "record",
            "--job",
            "nope",
            "--output",
            "PR",
            "--baseline",
            "-",
            "--ref",
            "-",
        )
        self.assertEqual(proc.returncode, 4)
        self.assertFalse((self.repo / "maintenance/runs").exists())

    def test_one_record_per_job_and_day(self):
        self.record("2026-11-01", "doc-drift")
        proc = run_runs(
            self.repo,
            "record",
            "--job",
            "doc-drift",
            "--output",
            "PR",
            "--baseline",
            "-",
            "--ref",
            "-",
            "--date",
            "2026-11-01",
        )
        self.assertEqual(proc.returncode, 4)
        self.assertIn("exists; one record per job and day", proc.stderr)


class Record(RunsRepo):
    def test_record_help_shows_the_baseline_as_the_summary_without_its_prefix(self):
        # The baseline script prints "baseline: N/8 passed"; the record holds "N/8 passed" (#126).
        self.assertIn('e.g. "8/8 passed"', self.runs("record", "--help"))
        self.assertIn('--baseline "8/8 passed"', self.runs("--help"))

    def test_record_writes_every_field_on_one_line(self):
        self.runs(
            "record",
            "--job",
            "deps-audit",
            "--output",
            "report (3\nfindings)",
            "--baseline",
            "8/8 passed",
            "--ref",
            "maintenance/deps-audit-2026-11-06",
            "--report",
            "maintenance/reports/2026-11-06-deps-audit.md",
            "--date",
            "2026-11-06",
        )
        text = (self.repo / "maintenance/runs/2026-11-06-deps-audit.md").read_text(
            "utf-8"
        )
        self.assertEqual(
            text,
            "# Run 2026-11-06 deps-audit\n\n- date: 2026-11-06\n- job: deps-audit\n"
            "- output: report (3 findings)\n- baseline: 8/8 passed\n"
            "- ref: maintenance/deps-audit-2026-11-06\n"
            "- report: maintenance/reports/2026-11-06-deps-audit.md\n",
        )


if __name__ == "__main__":
    unittest.main()
