"""The ad-hoc-job skill answers once, with one numbered overview of all jobs (#430).

The orchestrator waits for every job-runner agent and sends no message per finished agent.
Step 4 starts with one numbered table across all jobs, then one line each for leave-as-is
verdicts, jobs with nothing found and blocked scans. Evidence stays in the agents' answers:
the user asks for details, and for issues, by finding number. The closing line is unchanged.

Run: python3 -m unittest tests/test_docs_ad_hoc_answer.py
"""

from __future__ import annotations

import re
import unittest

from tests.asset_support import PLUGIN
from tests.test_docs_coverage import section

AD_HOC_SKILL = PLUGIN / "skills/ad-hoc-job/SKILL.md"
README = PLUGIN / "README.md"
CLOSING = "`Ad-hoc job: nothing written, cooldown unchanged.`"


def flat(text: str) -> str:
    return " ".join(text.split())


def step(steps: str, number: int) -> str:
    match = re.search(rf"^{number}\. (.*?)(?=^\S|\Z)", steps, re.MULTILINE | re.DOTALL)
    if match is None:
        raise AssertionError(f"no step {number}")
    return match[1]


class AdHocAnswer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = AD_HOC_SKILL.read_text(encoding="utf-8")
        steps = section(cls.skill, "Steps")
        cls.start = flat(step(steps, 3))
        cls.answer_raw = step(steps, 4)
        cls.answer = flat(cls.answer_raw)

    def test_waits_for_all_agents_without_interim_messages(self):
        self.assertIn("Wait until every agent has returned.", self.start)
        self.assertIn(
            "Send the user no message while agents still run, not even a status line "
            "when one of them finishes: the skill answers once, in step 4.",
            self.start,
        )

    def test_answer_is_one_numbered_table_across_jobs(self):
        self.assertIn("one overview of all jobs, not one section per job", self.answer)
        self.assertIn("Number the findings from 1 across all jobs", self.answer)
        self.assertIn("| # | Job | Finding | Location | Proposal |", self.answer_raw)
        self.assertNotIn("one section per job in the", self.answer)

    def test_lines_below_the_table(self):
        below = self.answer[self.answer.index("Below the table") :]
        for line in ('"leave as is"', "`Nothing found.`", "every *Blocked* line"):
            self.assertIn(line, below)
        self.assertIn("A blocked scan files no issue.", below)

    def test_evidence_stays_with_the_agents(self):
        self.assertIn(
            "Leave out the evidence, diffs and measurements: they stay in the agents' "
            "answers, for [details on request](#details-on-request).",
            self.answer,
        )

    def test_closing_line_is_unchanged_and_last(self):
        self.assertTrue(self.answer.endswith(f"End with one line: {CLOSING}"))

    def test_details_by_finding_number(self):
        details = flat(section(self.skill, "Details on request"))
        self.assertIn('asks for a finding by its number ("details for #3")', details)
        self.assertIn("from its agent's answer as the agent returned it", details)
        self.assertIn("refused with the valid numbers", details)

    def test_issues_by_finding_number(self):
        issues = flat(section(self.skill, "Issues on request"))
        self.assertIn(
            '"file issues for 1, 4" for the findings with those numbers', issues
        )
        self.assertIn("Refuse a number the overview did not give", issues)

    def test_readme_names_the_overview(self):
        readme = flat(README.read_text(encoding="utf-8"))
        self.assertIn(
            "The findings of all jobs appear in the chat as one numbered overview; "
            "ask for details or issues by number.",
            readme,
        )


if __name__ == "__main__":
    unittest.main()
