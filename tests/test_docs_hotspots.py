"""The `hotspots` job (#363) is described the same way wherever a reader meets it.

The job reference (`hotspots.md`) names the churn window, the complexity measure per
language and the evidence rule; the job-runner agent defers to the entry's first-run window; the
ad-hoc mode table and this repo's catalog carry the job.

Run: python3 -m unittest tests/test_docs_hotspots.py
"""

from __future__ import annotations

import re
import unittest

from tests.asset_support import JOB_RUNNER, PLUGIN, ROOT, SKILL, TEMPLATE, catalog
from tests.test_docs_coverage import section

JOBS = PLUGIN / "skills/maintenance-run/references/jobs.md"
HOTSPOTS = PLUGIN / "skills/maintenance-run/references/hotspots.md"
AD_HOC_SKILL = PLUGIN / "skills/ad-hoc-job/SKILL.md"


def hotspots_reference() -> str:
    """The job's `## hotspots` entry links to the file that holds its rules."""
    assert "(hotspots.md)" in section(JOBS.read_text(encoding="utf-8"), "hotspots")
    return HOTSPOTS.read_text(encoding="utf-8")


def first_run_days(text: str) -> list[str]:
    return re.findall(r"(\d+) days", " ".join(text.split()))


class HotspotsEntry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entry = hotspots_reference()
        cls.flat = " ".join(cls.entry.split())

    def test_names_the_churn_window(self):
        self.assertIn(
            "**Churn window:** the commits since the job's last run", self.flat
        )
        self.assertEqual(first_run_days(self.entry), ["90"])
        self.assertIn("git log --since=<window start>", self.entry)

    def test_counts_churn_on_the_full_history(self):
        # A shallow clone undercounts churn without an error (#393).
        self.assertIn(
            "apply *Full history* at the top of [Job details](jobs.md)", self.flat
        )
        self.assertLess(
            self.flat.index("*Full history*"), self.flat.index("Count only sources")
        )
        jobs = " ".join(JOBS.read_text(encoding="utf-8").split())
        rule = jobs[jobs.index("**Full history:**") : jobs.index("## deps-audit")]
        for text in (
            "git rev-parse --is-shallow-repository",
            "git fetch --unshallow origin",
            "`[blocked]`",
            "`report (blocked: shallow clone)`",
            "does not move the window",
        ):
            self.assertIn(text, rule)

    def test_a_shallow_clone_block_does_not_move_the_window(self):
        # A blocked run counted no churn: its record must not start the next window (#393).
        self.assertIn("names `shallow clone` counted no churn", self.flat)
        jobs = " ".join(JOBS.read_text(encoding="utf-8").split())
        scope = jobs[jobs.index("## semantic-duplication") :]
        scope = scope[: scope.index("```")]
        self.assertIn("names `shallow clone`", scope)

    def test_skill_names_the_shallow_clone_output_of_a_blocked_scan(self):
        # SKILL.md must name the output that mutation_since skips (#453), as jobs.md does.
        skill = " ".join(SKILL.read_text(encoding="utf-8").split())
        blocked = skill[skill.index("**Blocked scan (scanner exit 6).**") :]
        blocked = blocked[: blocked.index("## Step 6")]
        self.assertIn("*Full history*", blocked)
        self.assertIn("`report (blocked: shallow clone)`", blocked)
        self.assertIn("`report (blocked)`", blocked)

    def test_names_a_complexity_measure_per_language(self):
        for language, tool in (
            ("Python", "--select C901"),
            ("R", "lintr::cyclocomp_linter"),
            ("Bash", "decision points"),
        ):
            with self.subTest(language=language):
                item = re.search(
                    rf"^- {language}: (.*?)(?=^- |^\S)",
                    self.entry,
                    re.MULTILINE | re.DOTALL,
                )
                assert item is not None, f"no '- {language}:' item"
                self.assertIn(tool, item.group(1))

    def test_states_the_evidence_rule_and_the_output(self):
        self.assertIn("**No evidence, no finding.**", self.flat)
        for verdict in ("**refactor**", "**leave**"):
            self.assertIn(verdict, self.flat)
        self.assertIn("the commit count", self.flat)
        self.assertIn("maintenance/reports/<YYYY-MM-DD>-hotspots.md", self.flat)
        self.assertIn("**No PR**", self.flat)


class HotspotsElsewhere(unittest.TestCase):
    def test_job_runner_uses_the_same_first_run_window(self):
        runner = " ".join(JOB_RUNNER.read_text(encoding="utf-8").split())
        self.assertTrue(first_run_days(hotspots_reference()))
        self.assertIn(
            "else the first-run window the entry names, else 30 days ago", runner
        )

    def test_plugin_readme_names_the_catalog_cooldown_range(self):
        cooldowns = [
            int(days)
            for days in re.findall(
                r"^\| \d+ \| `[^`]+` \|.*\| (\d+)d \|$",
                TEMPLATE.read_text(encoding="utf-8"),
                re.MULTILINE,
            )
        ]
        readme = " ".join((PLUGIN / "README.md").read_text(encoding="utf-8").split())
        self.assertIn(
            f"with cooldowns from {min(cooldowns)} to {max(cooldowns)} days", readme
        )

    def test_ad_hoc_mode_table_runs_it_in_repo_mode_only(self):
        skill = AD_HOC_SKILL.read_text(encoding="utf-8")
        self.assertIn("| `hotspots` | yes | no |", skill)
        self.assertIn("`hotspots` ranks", " ".join(skill.split()))

    def test_this_repo_catalog_has_the_template_row_and_question(self):
        template = catalog.parse_catalog(TEMPLATE.read_text(encoding="utf-8"), "t")
        here = catalog.parse_catalog(
            (ROOT / "MAINTENANCE.md").read_text(encoding="utf-8"), "MAINTENANCE.md"
        )
        self.assertEqual(here.rows["hotspots"].fields, template.rows["hotspots"].fields)
        self.assertEqual(
            here.questions["hotspots"].text, template.questions["hotspots"].text
        )


if __name__ == "__main__":
    unittest.main()
