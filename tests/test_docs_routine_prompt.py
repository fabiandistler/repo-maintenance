"""The weekly routine's prompt does not make the GitHub MCP tools a requirement (#415).

SKILL.md uses the GitHub MCP tools where the session has them and `gh api` REST
otherwise. The routine prompt must say the same, so a run whose MCP server does not
connect keeps going over REST instead of stopping.

Run: python3 -m unittest tests/test_docs_routine_prompt.py
"""

from __future__ import annotations

import re
import unittest

from tests.asset_support import ROOT

ROUTINE = ROOT / "docs/agents/weekly-maintenance-routine.md"


def prompt_block() -> str:
    """The fenced text block under `## Prompt`, which every routine run follows."""
    text = ROUTINE.read_text(encoding="utf-8")
    after = text.split("\n## Prompt\n", 1)[1]
    match = re.search(r"^```text\n(.*?)^```", after, re.MULTILINE | re.DOTALL)
    assert match, "no fenced text block under ## Prompt"
    return match.group(1)


def step(block: str, number: int) -> str:
    match = re.search(rf"^{number}\. (.*)$", block, re.MULTILINE)
    assert match, f"no step {number} in the prompt"
    return match.group(1)


class GithubAccessStep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.step = step(prompt_block(), 4)

    def test_mcp_tools_are_used_only_where_the_session_has_them(self):
        self.assertIn("if the session has them", self.step)
        self.assertNotIn("use the GitHub MCP tools (mcp__github__*) for", self.step)

    def test_gh_api_rest_covers_prs_search_and_issues(self):
        self.assertIn("`gh api` REST covers every step", self.step)
        for endpoint in ("`repos/.../pulls`", "`search/issues`", "`repos/.../issues`"):
            with self.subTest(endpoint=endpoint):
                self.assertIn(endpoint, self.step)

    def test_missing_mcp_tools_never_stop_a_run(self):
        self.assertIn("Missing MCP tools are never a reason to stop.", self.step)

    def test_graphql_porcelain_is_still_ruled_out(self):
        self.assertIn("`gh pr` and `gh issue` fail with HTTP 403", self.step)


if __name__ == "__main__":
    unittest.main()
