"""CLI tests for the read-only run report check."""

import tempfile
from pathlib import Path

from tests.test_runs_due import RunsRepo, run_runs


class CheckReports(RunsRepo):
    def test_existing_and_omitted_references_pass_from_a_subdirectory(self):
        self.assertEqual(run_runs(self.repo, "check-reports").returncode, 0)
        self.record("2026-11-01", "doc-drift")
        self.touch("report with spaces.md")
        self.record("2026-11-02", "doc-drift", "report with spaces.md")
        proc = run_runs(self.repo / "maintenance/runs", "check-reports")
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_explicit_empty_fields_are_reported_and_still_count_for_cooldown(self):
        omitted = self.record("2026-11-01", "doc-drift")
        generated = self.record("2026-11-02", "doc-drift", "")
        handwritten = self.record("2026-11-03", "doc-drift")
        with (self.repo / handwritten).open("a", encoding="utf-8") as record:
            record.write("- report:\n")
        proc = run_runs(self.repo, "check-reports")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn(generated, proc.stdout)
        self.assertIn(handwritten, proc.stdout)
        self.assertNotIn(omitted, proc.stdout)
        self.assertIn("last 2026-11-03", self.due()["doc-drift"])

    def test_lists_every_broken_reference_without_writing(self):
        self.record("2026-11-01", "doc-drift")
        self.touch("present.md")
        self.record("2026-11-02", "doc-drift", "present.md")
        expected = {}
        for day, path in enumerate(
            ["missing.md", "another missing.md", "maintenance"], start=3
        ):
            expected[self.record(f"2026-11-{day:02d}", "doc-drift", path)] = path
        before = {path: (self.repo / path).read_bytes() for path in self.files()}
        proc = run_runs(self.repo, "check-reports")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        lines = proc.stdout.splitlines()
        self.assertEqual(len(lines), len(expected))
        for line, (record, report) in zip(lines, expected.items()):
            self.assertIn(record, line)
            self.assertIn(report, line)
        self.assertEqual(
            before, {path: (self.repo / path).read_bytes() for path in self.files()}
        )

    def test_external_targets_are_not_repository_reports(self):
        self.record("2026-11-01", "doc-drift", str(self.repo / "MAINTENANCE.md"))
        with tempfile.TemporaryDirectory(dir=self.repo.parent) as outside:
            external_report = Path(outside) / "external.md"
            external_report.touch()
            (self.repo / "linked.md").symlink_to(external_report)
            self.record("2026-11-02", "doc-drift", "linked.md")
            self.record(
                "2026-11-03",
                "doc-drift",
                f"../{external_report.parent.name}/external.md",
            )
            proc = run_runs(self.repo, "check-reports")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(len(proc.stdout.splitlines()), 3)
