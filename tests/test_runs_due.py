"""Offline tests for maintenance-runs.py: `due` and `record` (#90).

The score per job comes from the run records under maintenance/runs/ and the cooldowns in
MAINTENANCE.md: a job never run first, the highest score wins, ties go to catalog order.

Run: python3 -m unittest tests/test_runs_due.py
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.asset_support import SCRIPT, TEMPLATE, TempRepo, catalog

RUNS_SCRIPT = SCRIPT.parent / "maintenance-runs.py"
TODAY = "2026-11-08"
# The template's jobs in catalog order, read with the parser the scripts use (#361), so
# a job added to the template does not break the tests that record "every other job".
CATALOG_JOBS = tuple(
    catalog.parse_catalog(TEMPLATE.read_text(encoding="utf-8"), TEMPLATE.name).rows
)


def jobs_except(*jobs: str) -> list[str]:
    """Every template job but `jobs`, in catalog order; each of `jobs` must exist."""
    unknown = [job for job in jobs if job not in CATALOG_JOBS]
    if unknown:
        raise ValueError(f"not in the template job table: {unknown}")
    return [job for job in CATALOG_JOBS if job not in jobs]


def run_runs(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RUNS_SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


RECORD_ARGS = (
    ("--job", "doc-drift"),
    ("--output", "PR"),
    ("--baseline", "green"),
    ("--ref", "maintenance/doc-drift-2026-11-08"),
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

    def record(self, date: str, job: str, report: str | None = None) -> str:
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
            *(("--report", report) if report is not None else ()),
        )
        return f"maintenance/runs/{date}-{job}.md"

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

    def test_hotspots_is_listed_with_its_60_day_cooldown(self):
        # #363: the 60-day job is scored like any other.
        self.assertIn("hotspots                60d  last -", self.due()["hotspots"])
        for job in jobs_except("hotspots"):
            self.record("2026-11-07", job)
        self.record("2026-09-09", "hotspots")  # 60 / 60
        table = self.due()
        self.assertIn(
            "last 2026-09-09  due from 2026-11-08  score  1.00  due", table["hotspots"]
        )
        self.assertIn("next      hotspots (score 1.00, cooldown 60d)", table["next"])

    def test_agent_doc_drift_is_listed_with_its_cooldown(self):
        # #362: the job is due until its first run, then after 14 days.
        self.assertIn("score   inf  due", self.due()["agent-doc-drift"])
        self.record("2026-10-25", "agent-doc-drift")  # 14 / 14
        self.assertIn(
            "last 2026-10-25  due from 2026-11-08  score  1.00  due",
            self.due()["agent-doc-drift"],
        )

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
        for job in jobs_except("deps-audit"):
            self.record("2026-11-07", job)
        self.record("2026-10-11", "deps-audit")  # 28 / 7 = 4.00
        self.assertIn("next      deps-audit (score 4.00", self.due()["next"])
        self.record("2026-10-10", "doc-drift")  # older record: the newest one counts
        self.assertIn("score  0.07  not due", self.due()["doc-drift"])

    def test_ties_go_to_catalog_order(self):
        tied = ("dead-exports", "doc-drift", "error-edges")
        for job in jobs_except(*tied):
            self.record("2026-11-07", job)
        for job in tied:  # 14 / 14 each
            self.record("2026-10-25", job)
        self.assertIn("next      doc-drift (score 1.00", self.due()["next"])

    def test_a_skipped_job_is_never_next(self):
        self.assertIn("skipped (open PR)", self.due("deps-audit")["deps-audit"])
        self.assertIn("next      doc-drift", self.due("deps-audit")["next"])

    def test_no_job_due_names_the_earliest(self):
        for job in CATALOG_JOBS:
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
        for job in jobs_except("dead-exports"):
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


class ExitCodes(RunsRepo):
    """The exit-code contract of --help: 2 usage, 3 environment, never a traceback (#192)."""

    def test_outside_a_git_repo_exits_3_without_a_traceback(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        env = dict(os.environ, GIT_CEILING_DIRECTORIES=str(Path(outside.name).parent))
        proc = subprocess.run(
            [sys.executable, str(RUNS_SCRIPT), "due"],
            cwd=outside.name,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertIn("Not inside a Git repository", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_no_verb_is_a_usage_error(self):
        proc = run_runs(self.repo)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_record_without_a_required_option_exits_2_and_writes_nothing(self):
        for missing, _ in RECORD_ARGS:
            with self.subTest(missing=missing):
                args = [
                    part
                    for option, value in RECORD_ARGS
                    if option != missing
                    for part in (option, value)
                ]
                proc = run_runs(self.repo, "record", *args)
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertIn(missing, proc.stderr)
                self.assertFalse((self.repo / "maintenance/runs").exists())

    def test_a_record_date_field_that_is_no_date_exits_3(self):
        runs = self.repo / "maintenance/runs"
        runs.mkdir(parents=True)
        (runs / "2026-13-45-doc-drift.md").write_text(
            "- date: 2026-13-45\n- job: doc-drift\n- output: PR\n- baseline: -\n- ref: -\n",
            encoding="utf-8",
        )
        proc = run_runs(self.repo, "due")
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertIn("'2026-13-45' is not a YYYY-MM-DD date", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def set_deps_audit_cooldown(self, cooldown: str) -> None:
        catalog = self.repo / "MAINTENANCE.md"
        text = catalog.read_text(encoding="utf-8")
        self.assertIn("| `deps-audit` | yes | Report | 7d |", text)
        text = text.replace(
            "| `deps-audit` | yes | Report | 7d |",
            f"| `deps-audit` | yes | Report | {cooldown} |",
        )
        catalog.write_text(text, encoding="utf-8")

    def test_a_cooldown_of_0d_exits_3(self):
        self.record("2026-11-07", "deps-audit")
        self.set_deps_audit_cooldown("0d")
        proc = run_runs(self.repo, "due", "--today", TODAY)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertIn("cooldown '0d' is not <days>d or off", proc.stderr)

    def test_a_cooldown_of_1d_is_accepted(self):
        self.record("2026-11-06", "deps-audit")  # 2 / 1
        self.set_deps_audit_cooldown("1d")
        self.assertIn("   1d  last 2026-11-06", self.due()["deps-audit"])
        self.assertIn("score  2.00  due", self.due()["deps-audit"])

    def test_a_record_whose_field_date_is_earlier_than_its_name_exits_3(self):
        runs = self.repo / "maintenance/runs"
        runs.mkdir(parents=True)
        (runs / "2026-10-02-doc-drift.md").write_text(
            "- date: 2026-10-01\n- job: doc-drift\n- output: PR\n- baseline: -\n- ref: -\n",
            encoding="utf-8",
        )
        proc = run_runs(self.repo, "due")
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertIn("2026-10-02-doc-drift.md: date and job say", proc.stderr)

    def test_a_date_option_that_is_no_date_names_the_format(self):
        proc = run_runs(self.repo, "due", "--today", "nonsense")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("expected YYYY-MM-DD", proc.stderr)


class ForeignFiles(RunsRepo):
    """Files in maintenance/runs/ that are not records are skipped, not rejected (#192)."""

    def test_a_dotfile_does_not_hide_the_records_after_it(self):
        self.record("2026-11-07", "deps-audit")
        (self.repo / "maintenance/runs/.gitkeep").write_text("", encoding="utf-8")
        out = self.runs("due", "--today", TODAY)
        self.assertIn(f"runs      maintenance/runs: 1 records, today {TODAY}", out)
        self.assertIn("score  0.14  not due", self.due()["deps-audit"])
        self.assertIn("next      doc-drift", self.due()["next"])

    def test_files_that_are_not_md_are_skipped(self):
        # README has no suffix (sorts before .md), notes.txt one that sorts after it.
        self.record("2026-11-07", "deps-audit")
        runs = self.repo / "maintenance/runs"
        (runs / "README").write_text("Run records, one per run.\n", encoding="utf-8")
        (runs / "notes.txt").write_text("notes\n", encoding="utf-8")
        out = self.runs("due", "--today", TODAY)
        self.assertIn(f"runs      maintenance/runs: 1 records, today {TODAY}", out)
        self.assertIn("score  0.14  not due", self.due()["deps-audit"])


class Ordering(RunsRepo):
    """Which job `next` names, and the lines around it (#192)."""

    def test_the_higher_of_two_finite_scores_wins_against_catalog_order(self):
        for job in jobs_except("deps-audit", "doc-drift"):
            self.record("2026-11-07", job)
        self.record("2026-10-25", "deps-audit")  # 14 / 7 = 2.00, first in catalog order
        self.record("2026-10-25", "doc-drift")  # 14 / 14 = 1.00
        table = self.due()
        self.assertIn("score  2.00  due", table["deps-audit"])
        self.assertIn("score  1.00  due", table["doc-drift"])
        self.assertEqual(
            "next      deps-audit (score 2.00, cooldown 7d)", table["next"]
        )

    def test_the_earliest_line_names_the_soonest_job_not_the_first(self):
        for job in jobs_except("doc-drift"):  # deps-audit due from 2026-11-14
            self.record("2026-11-07", job)
        self.record("2026-10-26", "doc-drift")  # due from 2026-11-09
        self.assertEqual(
            "next      none: no job is due; earliest doc-drift from 2026-11-09",
            self.due()["next"],
        )

    def test_only_unknown_skips_are_named(self):
        out = self.runs("due", "--today", TODAY, "--skip", "deps-audit", "init")
        skip_lines = [line for line in out.splitlines() if line.startswith("skip ")]
        self.assertEqual(["skip      init: not in the job table, ignored"], skip_lines)

    def test_help_describes_the_script(self):
        self.assertIn(
            "which job is due, from one record file per run (#90)", self.runs("--help")
        )


class RecordFile(RunsRepo):
    def test_a_record_is_not_executable(self):
        self.record("2026-11-07", "deps-audit")
        mode = (self.repo / "maintenance/runs/2026-11-07-deps-audit.md").stat().st_mode
        self.assertEqual(mode & 0o111, 0, oct(mode))


if __name__ == "__main__":
    unittest.main()
