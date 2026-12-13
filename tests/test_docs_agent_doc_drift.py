"""The `agent-doc-drift` job (#362) is described the same way wherever a reader meets it.

The job reference (`agent-doc-drift.md`) states the evidence rule, the docs-only boundary
and which commands a run never executes; the ad-hoc mode table runs the job in both modes,
and the job-runner agent delivers it as a change job.

Run: python3 -m unittest tests/test_docs_agent_doc_drift.py
"""

from __future__ import annotations

import unittest

from tests.asset_support import JOB_RUNNER, PLUGIN, ROOT
from tests.test_docs_coverage import AD_HOC_SKILL, JOBS, mode_cells, section

AGENT_DOC_DRIFT = PLUGIN / "skills/maintenance-run/references/agent-doc-drift.md"


def agent_doc_drift_reference() -> str:
    """The job's `## agent-doc-drift` entry links to the file that holds its rules."""
    entry = section(JOBS.read_text(encoding="utf-8"), "agent-doc-drift")
    assert "(agent-doc-drift.md)" in entry
    return AGENT_DOC_DRIFT.read_text(encoding="utf-8")


class AgentDocDrift(unittest.TestCase):
    """#362: the job's reference states its evidence rule and boundary, and the readers
    that sort jobs by kind name it as a change job."""

    @classmethod
    def setUpClass(cls):
        cls.flat = " ".join(agent_doc_drift_reference().split())

    def test_entry_states_the_evidence_rule_and_the_docs_only_boundary(self):
        self.assertIn("**Evidence rule: one command per claim.**", self.flat)
        self.assertIn("**Only these docs are touched, never code.**", self.flat)
        self.assertIn("maintenance/reports/<YYYY-MM-DD>-agent-doc-drift.md", self.flat)

    def test_entry_never_runs_a_command_that_writes_outside_the_tree(self):
        self.assertIn("A command that writes outside the tree", self.flat)
        self.assertIn("`git push`", self.flat)
        self.assertIn("installs hooks is never run", self.flat)

    def test_a_name_counts_only_in_its_defining_file(self):
        self.assertIn(
            "a `git grep` hit counts only in that defining file, never in the doc being"
            " checked",
            self.flat,
        )

    def test_labels_are_checked_over_rest_not_graphql(self):
        # `gh label list` is GraphQL-backed and fails where GraphQL is blocked (#366).
        rest = """`gh api --paginate "repos/{owner}/{repo}/labels" --jq '.[].name'`"""
        self.assertIn(rest, AGENT_DOC_DRIFT.read_text(encoding="utf-8"))
        # The analogues row refers to the reference instead of restating the command.
        for doc in (AGENT_DOC_DRIFT, ROOT / "docs" / "maintenance-scanners.md"):
            with self.subTest(doc=doc.name):
                self.assertNotIn("gh label list", doc.read_text(encoding="utf-8"))

    def test_ad_hoc_job_runs_it_in_both_modes(self):
        cells = (
            mode_cells(AD_HOC_SKILL.read_text(encoding="utf-8"), column)
            for column in ("Repo mode", "Diff mode")
        )
        self.assertEqual(["yes", "yes"], [c["agent-doc-drift"] for c in cells])

    def test_job_runner_delivers_it_as_a_change_job(self):
        runner = JOB_RUNNER.read_text(encoding="utf-8")
        delivery = " ".join(section(runner, "Read-only delivery").split())
        self.assertIn("`agent-doc-drift`, `dead-exports`", delivery)
        self.assertIn("(`agent-doc-drift`)", section(runner, "Diff mode"))


if __name__ == "__main__":
    unittest.main()
