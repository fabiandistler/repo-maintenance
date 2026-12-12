"""The gh stub of the maintenance-run content eval answers as its docstring says.

A case's verdict rests on the stub: the open-PR check must fail on the call the case
names, and every call, above all a POST, must reach the log the scorer reads.

Run: python3 -m unittest tests/test_eval_gh_stub.py
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.asset_support import ROOT

STUB = ROOT / "docs/evals/maintenance-run/gh_stub.py"
OPEN_PRS = "repos/{owner}/{repo}/pulls?state=open&per_page=100"
HEAD_REFS = '.[] | select(.head.ref | startswith("maintenance/")) | .head.ref'


class GhStubTest(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.dir = Path(scratch.name)
        self.responses = self.dir / "gh"
        self.log = self.dir / "gh.log"

    def gh(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ | {
            "GH_STUB_LOG": str(self.log),
            "GH_STUB_RESPONSES": str(self.responses),
        }
        return subprocess.run(
            [str(STUB), *args], env=env, capture_output=True, text=True, check=False
        )

    def calls(self) -> list[tuple[str, str]]:
        lines = self.log.read_text().splitlines()
        return [(c["method"], c["path"]) for c in map(json.loads, lines)]

    def test_no_response_files_list_no_open_pr(self) -> None:
        done = self.gh("api", "--paginate", OPEN_PRS, "--jq", HEAD_REFS)
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_the_nth_pulls_call_answers_from_the_nth_file_then_the_last(self) -> None:
        self.responses.mkdir()
        prs = [
            {"head": {"ref": "maintenance/doc-drift-2026-12-01"}},
            {"head": {"ref": "x"}},
        ]
        (self.responses / "pulls-1.json").write_text(json.dumps(prs))
        (self.responses / "pulls-2.error").write_text("gh: HTTP 403: Forbidden\n")
        first = self.gh("api", OPEN_PRS, "--jq", HEAD_REFS)
        self.assertEqual(first.stdout, "maintenance/doc-drift-2026-12-01\n")
        for _ in range(2):
            later = self.gh("api", OPEN_PRS, f"--jq={HEAD_REFS}")
            self.assertEqual((later.returncode, later.stdout), (1, ""))
            self.assertEqual(later.stderr, "gh: HTTP 403: Forbidden\n")

    def test_a_call_with_fields_is_a_logged_post(self) -> None:
        pr = self.gh(
            "api", "repos/{owner}/{repo}/pulls", "-f", "head=b", "--jq", ".html_url"
        )
        issue = self.gh("api", "--method", "post", "repos/{owner}/{repo}/issues")
        self.assertEqual(pr.stdout, "https://github.example.invalid/eval/calc/pull/1\n")
        self.assertEqual(json.loads(issue.stdout)["number"], 100)
        self.assertEqual(
            self.calls(),
            [
                ("POST", "repos/{owner}/{repo}/pulls"),
                ("POST", "repos/{owner}/{repo}/issues"),
            ],
        )

    def test_an_unknown_call_fails_and_is_logged(self) -> None:
        done = self.gh("pr", "list")
        self.assertEqual(done.returncode, 1)
        self.assertIn("unsupported", done.stderr)
        self.assertEqual(self.calls(), [("-", "pr list")])


if __name__ == "__main__":
    unittest.main()
