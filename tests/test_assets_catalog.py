"""Offline tests for maintenance-assets.py: MAINTENANCE.md against the template.

Run: python3 -m unittest tests/test_assets_catalog.py
"""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from tests.asset_support import (
    PLUGIN,
    ROOT,
    TEMPLATE,
    TempRepo,
    asset_list,
    catalog,
    newest_job,
    run_script,
    without_job,
    without_newest_job,
)


def with_last_run_column(text: str) -> str:
    """The catalog as it was before the run records (#90): a Last run column of `-`."""
    text = text.replace(
        "| Cooldown |\n|---|---|---|---|---|\n",
        "| Cooldown | Last run |\n|---|---|---|---|---|---|\n",
    )
    return re.sub(
        r"^(\| \d+ \| `[\w-]+` \|.*\| \d+d \|)$", r"\1 - |", text, flags=re.MULTILINE
    )


class CatalogJobs(TempRepo):
    def setUp(self):
        super().setUp()
        self.catalog = self.repo / "MAINTENANCE.md"
        self.template = TEMPLATE.read_text(encoding="utf-8")

    def write_catalog(self, text: str) -> None:
        self.catalog.write_text(text, encoding="utf-8")

    def without_newest_job(self) -> str:
        return without_newest_job(self.template)

    @property
    def newest(self) -> str:
        return newest_job(self.template)

    @property
    def newest_number(self) -> int:
        return catalog.parse_catalog(self.template, "template").rows[self.newest].number

    def test_the_template_parses_and_lists_mutation_survivors(self):
        # #236: one report job on a 30-day cooldown, after asset-drift.
        template = catalog.parse_catalog(self.template, "template")
        self.assertIn("asset-drift", template.rows)
        job = template.rows["mutation-survivors"]
        self.assertEqual((9, ("yes", "Report", "30d")), (job.number, job.fields))
        self.assertEqual(set(template.rows), set(template.questions))

    def test_the_template_lists_hotspots(self):
        # #363: a report job on a 60-day cooldown, no scanner, after mutation-survivors.
        template = catalog.parse_catalog(self.template, "template")
        job = template.rows["hotspots"]
        self.assertEqual((10, ("no", "Report", "60d")), (job.number, job.fields))
        self.assertIn("busy but healthy?", template.questions["hotspots"].text)

    def test_a_catalog_without_hotspots_reports_it_missing(self):
        # #363: a repo bootstrapped before the job existed; asset-drift names it.
        self.write_catalog(without_job(self.template, "hotspots"))
        self.assertEqual(
            ["missing-job      hotspots: not in MAINTENANCE.md: `append-jobs` adds it"],
            catalog.catalog_drift(self.repo, asset_list.Plugin(PLUGIN, None)),
        )
        self.assertIn(
            "missing-job      hotspots: not in MAINTENANCE.md",
            self.run_ok("check", "--ci", "none"),
        )

    def test_the_template_lists_agent_doc_drift(self):
        # #362: a change job on a 14-day cooldown, whose question states the evidence
        # rule (one command per claim) and the docs-only boundary.
        template = catalog.parse_catalog(self.template, "template")
        job = template.rows["agent-doc-drift"]
        self.assertEqual((11, ("no", "PR", "14d")), (job.number, job.fields))
        question = " ".join(template.questions["agent-doc-drift"].text.split())
        self.assertIn("proven by one command", question)
        self.assertIn("Only these docs are touched.", question)
        self.assertEqual(
            catalog.parse_catalog(
                (ROOT / "MAINTENANCE.md").read_text(encoding="utf-8"), "MAINTENANCE.md"
            )
            .rows["agent-doc-drift"]
            .fields,
            job.fields,
        )

    def test_a_catalog_without_agent_doc_drift_reports_it_missing(self):
        # #362: asset-drift carries the job to repos bootstrapped before it existed.
        self.write_catalog(without_job(self.template, "agent-doc-drift"))
        out = self.run_ok("check", "--ci", "none")
        self.assertIn("missing-job      agent-doc-drift: not in MAINTENANCE.md", out)
        self.assertIn("appended agent-doc-drift as job", self.run_ok("append-jobs"))
        self.assertIn(
            "| `agent-doc-drift` | no | PR | 14d |",
            self.catalog.read_text(encoding="utf-8"),
        )

    def test_a_missing_job_is_appended_and_nothing_else_changes(self):
        self.write_catalog(self.without_newest_job())
        out = self.run_ok("check", "--ci", "none")
        self.assertIn(f"missing-job      {self.newest}: not in MAINTENANCE.md", out)
        self.assertIn("summary   1 for `update` or `append-jobs`", out)
        self.assertEqual(
            f"appended {self.newest} as job {self.newest_number}\n",
            self.run_ok("append-jobs"),
        )
        self.assertEqual(self.catalog.read_text(encoding="utf-8"), self.template)

    def test_local_rows_and_history_stay_untouched(self):
        # A catalog from before the run records (#90), with the Last run column: a run
        # date, a local-only job, and an edited cooldown survive; the new job is numbered
        # after the local one and gets `-` in the old column.
        local = with_last_run_column(self.without_newest_job()).replace(
            "| 2 | `doc-drift` | no | PR | 14d | - |",
            "| 2 | `doc-drift` | no | PR | 7d | 2026-10-08 |",
        )
        own = self.newest_number
        last_row = next(
            line
            for line in reversed(local.splitlines(keepends=True))
            if re.match(r"\| \d+ \| `", line)
        )
        local = local.replace(
            last_row, last_row + f"| {own} | `own-job` | no | Report | 7d | - |\n"
        )
        self.write_catalog(local)
        self.assertIn(f"as job {own + 1}, Last run -", self.run_ok("append-jobs"))
        after = self.catalog.read_text(encoding="utf-8")
        self.assertIn("| 2 | `doc-drift` | no | PR | 7d | 2026-10-08 |", after)
        row = catalog.parse_catalog(self.template, "template").rows[self.newest]
        scanner, output, cooldown = row.fields
        self.assertIn(
            f"| {own} | `own-job` | no | Report | 7d | - |\n"
            f"| {own + 1} | `{self.newest}` | {scanner} | {output} | {cooldown} | - |\n",
            after,
        )
        self.assertIn(f"\n{own + 1}. **{self.newest}** - ", after)
        self.assertEqual(
            [
                line
                for line in after.splitlines()
                if not line.startswith((f"| {own + 1} |", f"{own + 1}. ", "   "))
            ],
            [line for line in local.splitlines() if not line.startswith("   ")],
        )

    def test_changed_rows_and_questions_are_only_reported(self):
        changed = self.template.replace("| PR | 14d |", "| PR | 7d |", 1).replace(
            "Proven by running the", "Proven by reading the"
        )
        self.write_catalog(changed)
        out = self.run_ok("check", "--ci", "none")
        self.assertIn(
            "changed-job      doc-drift: cooldown 7d here, 14d in the template", out
        )
        self.assertIn("changed-question doc-drift", out)
        self.assertIn("no template job is missing", self.run_ok("append-jobs"))
        self.assertEqual(self.catalog.read_text(encoding="utf-8"), changed)

    def test_a_retired_job_is_neither_missing_nor_changed_nor_re_added(self):
        # #147: a repo retires a job by setting its cooldown to `off`; its row and
        # question may differ from the template, and `asset-drift` stays quiet about it.
        retired = self.template.replace(
            "| 3 | `dead-exports` | yes | PR | 14d |",
            "| 3 | `dead-exports` | yes | PR | off |",
        ).replace("Is this export really dead", "Is this export dead")
        self.assertNotEqual(retired, self.template)
        self.write_catalog(retired)
        out = self.run_ok("check", "--ci", "none")
        self.assertNotIn("dead-exports", out)
        self.assertEqual(
            [], catalog.catalog_drift(self.repo, asset_list.Plugin(PLUGIN, None))
        )
        self.assertIn(
            "no template job is missing", self.run_ok("append-jobs", "--dry-run")
        )
        self.assertIn("no template job is missing", self.run_ok("append-jobs"))
        self.assertEqual(self.catalog.read_text(encoding="utf-8"), retired)

    def test_a_retired_job_does_not_hide_a_missing_one(self):
        retired = self.without_newest_job().replace(
            "| 3 | `dead-exports` | yes | PR | 14d |",
            "| 3 | `dead-exports` | yes | PR | off |",
        )
        self.write_catalog(retired)
        missing = f"missing-job      {self.newest}: not in MAINTENANCE.md"
        self.assertEqual(
            [f"{missing}: `append-jobs` adds it"],
            catalog.catalog_drift(self.repo, asset_list.Plugin(PLUGIN, None)),
        )
        self.assertEqual(
            f"appended {self.newest} as job {self.newest_number}\n",
            self.run_ok("append-jobs"),
        )
        self.assertIn(
            "| 3 | `dead-exports` | yes | PR | off |",
            self.catalog.read_text(encoding="utf-8"),
        )

    def test_append_dry_run_writes_nothing(self):
        self.write_catalog(self.without_newest_job())
        self.assertIn(
            f"would append {self.newest}", self.run_ok("append-jobs", "--dry-run")
        )
        self.assertEqual(
            self.catalog.read_text(encoding="utf-8"), self.without_newest_job()
        )

    def test_a_symlinked_catalog_is_not_written_through(self):
        with tempfile.TemporaryDirectory() as outside:
            elsewhere = Path(outside) / "MAINTENANCE.md"
            elsewhere.write_text(self.without_newest_job(), encoding="utf-8")
            self.catalog.symlink_to(elsewhere)
            proc = run_script(self.repo, "append-jobs")
            self.assertEqual(proc.returncode, 4)
            self.assertIn(
                "MAINTENANCE.md: is a symlink; not writing through it", proc.stderr
            )
            self.assertEqual(
                elsewhere.read_text(encoding="utf-8"), self.without_newest_job()
            )

    def test_an_unreadable_job_table(self):
        self.write_catalog("# MAINTENANCE\n\nno jobs here\n")
        out = self.run_ok("check", "--ci", "none")
        self.assertIn("catalog-unreadable MAINTENANCE.md: no '## Jobs' section.", out)
        proc = run_script(self.repo, "append-jobs")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("no '## Jobs' section", proc.stderr)


ROW = "| 1 | `deps-audit` | yes | Report | 7d |\n"


class JobsSectionSpan(unittest.TestCase):
    """#320: catalog parsing and migration share one section span."""

    def test_this_repos_catalog_and_the_template(self):
        for path in (ROOT / "MAINTENANCE.md", TEMPLATE):
            with self.subTest(path=path.name):
                text = path.read_text(encoding="utf-8")
                lines = text.splitlines(keepends=True)
                span = catalog.section(lines, "## Jobs")
                assert span is not None
                start, end = span
                self.assertEqual("## Jobs\n", lines[start])
                self.assertTrue(end == len(lines) or lines[end].startswith("## "))
                parsed = catalog.parse_catalog(text, path.name)
                self.assertTrue(
                    all(start < row.index < end for row in parsed.rows.values())
                )

    def test_spans(self):
        cases = {
            "jobs last": (["# M\n", "## Jobs\n", ROW, "\n"], (1, 4)),
            "a later section": (["## Jobs\n", ROW, "## Status\n", "x\n"], (0, 2)),
            "crlf": (["# M\r\n", "## Jobs\r\n", ROW, "## Next\r\n"], (1, 3)),
            "### inside": (["## Jobs\n", "### Retired\n", ROW, "## B\n"], (0, 3)),
            "duplicate heading": (["## Jobs\n", ROW, "## Jobs\n", ROW], (0, 2)),
            "trailing space is not the heading": (["## Jobs \n", ROW], None),
            "missing": (["# M\n", "## Status\n", ROW], None),
        }
        for name, (lines, span) in cases.items():
            with self.subTest(name):
                self.assertEqual(span, catalog.section(lines, "## Jobs"))

    def test_parse_catalog_reads_only_the_span(self):
        text = "## Jobs\n" + ROW + "## Other\n| 2 | `doc-drift` | yes | PR | 14d |\n"
        self.assertEqual({"deps-audit"}, set(catalog.parse_catalog(text, "t").rows))

    def test_a_missing_jobs_section_is_unreadable(self):
        with self.assertRaisesRegex(
            catalog.CatalogUnreadable, r"^t: no '## Jobs' section\.$"
        ):
            catalog.parse_catalog("## Status\n" + ROW, "t")


if __name__ == "__main__":
    unittest.main()
