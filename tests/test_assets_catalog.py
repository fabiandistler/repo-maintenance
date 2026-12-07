"""Offline tests for maintenance-assets.py: MAINTENANCE.md against the template.

Run: python3 -m unittest tests/test_assets_catalog.py
"""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from tests.asset_support import TEMPLATE, TempRepo, catalog, run_script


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

    def without_mutation_survivors(self) -> str:
        """The template as it was before job 9 existed, as target repos have it (#236)."""
        lines = self.template.splitlines(keepends=True)
        row = next(i for i, line in enumerate(lines) if "`mutation-survivors`" in line)
        item = next(
            i
            for i, line in enumerate(lines)
            if line.startswith("9. **mutation-survivors**")
        )
        end = item + 1
        while lines[end].startswith("   "):
            end += 1
        return "".join(lines[:row] + lines[row + 1 : item] + lines[end:])

    def test_the_template_parses_and_lists_mutation_survivors(self):
        # #236: one report job on a 30-day cooldown, after asset-drift.
        template = catalog.parse_catalog(self.template, "template")
        self.assertIn("asset-drift", template.rows)
        job = template.rows["mutation-survivors"]
        self.assertEqual((9, ("yes", "Report", "30d")), (job.number, job.fields))
        self.assertEqual(set(template.rows), set(template.questions))

    def test_a_missing_job_is_appended_and_nothing_else_changes(self):
        self.write_catalog(self.without_mutation_survivors())
        out = self.run_ok("check", "--ci", "none")
        self.assertIn("missing-job      mutation-survivors: not in MAINTENANCE.md", out)
        self.assertIn("summary   1 for `update` or `append-jobs`", out)
        self.assertEqual(
            "appended mutation-survivors as job 9\n", self.run_ok("append-jobs")
        )
        self.assertEqual(self.catalog.read_text(encoding="utf-8"), self.template)

    def test_local_rows_and_history_stay_untouched(self):
        # A catalog from before the run records (#90), with the Last run column: a run
        # date, a local-only job, and an edited cooldown survive; the new job is numbered
        # after the local one and gets `-` in the old column.
        local = with_last_run_column(self.without_mutation_survivors()).replace(
            "| 2 | `doc-drift` | no | PR | 14d | - |",
            "| 2 | `doc-drift` | no | PR | 7d | 2026-10-08 |",
        )
        local = local.replace(
            "| 8 | `asset-drift` | yes | PR or report | 30d | - |\n",
            "| 8 | `asset-drift` | yes | PR or report | 30d | - |\n"
            "| 9 | `own-job` | no | Report | 7d | - |\n",
        )
        self.write_catalog(local)
        self.assertIn("as job 10, Last run -", self.run_ok("append-jobs"))
        after = self.catalog.read_text(encoding="utf-8")
        self.assertIn("| 2 | `doc-drift` | no | PR | 7d | 2026-10-08 |", after)
        self.assertIn(
            "| 9 | `own-job` | no | Report | 7d | - |\n"
            "| 10 | `mutation-survivors` | yes | Report | 30d | - |\n",
            after,
        )
        self.assertIn("\n10. **mutation-survivors** - ", after)
        self.assertEqual(
            [
                line
                for line in after.splitlines()
                if not line.startswith(("| 10 |", "10. ", "   "))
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
        self.assertEqual([], catalog.catalog_drift(self.repo))
        self.assertIn(
            "no template job is missing", self.run_ok("append-jobs", "--dry-run")
        )
        self.assertIn("no template job is missing", self.run_ok("append-jobs"))
        self.assertEqual(self.catalog.read_text(encoding="utf-8"), retired)

    def test_a_retired_job_does_not_hide_a_missing_one(self):
        retired = self.without_mutation_survivors().replace(
            "| 3 | `dead-exports` | yes | PR | 14d |",
            "| 3 | `dead-exports` | yes | PR | off |",
        )
        self.write_catalog(retired)
        missing = "missing-job      mutation-survivors: not in MAINTENANCE.md"
        self.assertEqual(
            [f"{missing}: `append-jobs` adds it"], catalog.catalog_drift(self.repo)
        )
        self.assertEqual(
            "appended mutation-survivors as job 9\n", self.run_ok("append-jobs")
        )
        self.assertIn(
            "| 3 | `dead-exports` | yes | PR | off |",
            self.catalog.read_text(encoding="utf-8"),
        )

    def test_append_dry_run_writes_nothing(self):
        self.write_catalog(self.without_mutation_survivors())
        self.assertIn(
            "would append mutation-survivors", self.run_ok("append-jobs", "--dry-run")
        )
        self.assertEqual(
            self.catalog.read_text(encoding="utf-8"), self.without_mutation_survivors()
        )

    def test_a_symlinked_catalog_is_not_written_through(self):
        with tempfile.TemporaryDirectory() as outside:
            elsewhere = Path(outside) / "MAINTENANCE.md"
            elsewhere.write_text(self.without_mutation_survivors(), encoding="utf-8")
            self.catalog.symlink_to(elsewhere)
            proc = run_script(self.repo, "append-jobs")
            self.assertEqual(proc.returncode, 4)
            self.assertIn(
                "MAINTENANCE.md: is a symlink; not writing through it", proc.stderr
            )
            self.assertEqual(
                elsewhere.read_text(encoding="utf-8"), self.without_mutation_survivors()
            )

    def test_an_unreadable_job_table(self):
        self.write_catalog("# MAINTENANCE\n\nno jobs here\n")
        out = self.run_ok("check", "--ci", "none")
        self.assertIn("catalog-unreadable MAINTENANCE.md: no '## Jobs' section.", out)
        proc = run_script(self.repo, "append-jobs")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("no '## Jobs' section", proc.stderr)


if __name__ == "__main__":
    unittest.main()
