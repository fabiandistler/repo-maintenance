"""Guards the plugin's update path (#72).

Claude Code computes an installed plugin's version from `plugin.json` first, then from
the marketplace entry, and only falls back to the commit SHA when neither sets
`version`. A pinned `version` that is not bumped keeps every user on the cached copy,
so neither manifest may declare one: users then track commits.

The `job-runner` agent runs ad-hoc jobs, which write nothing (#310). It must list its tools,
since an agent without a `tools` line inherits every tool, and none of them may write.

Run: python3 -m unittest tests/test_plugin_manifests.py
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKETPLACE = ROOT / ".claude-plugin/marketplace.json"
JOB_RUNNER = ROOT / "plugins/repo-maintenance/agents/job-runner.md"
WRITE_TOOLS = {"Edit", "Write", "NotebookEdit"}


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class NoPinnedVersion(unittest.TestCase):
    def test_marketplace_entries_have_no_version(self):
        for entry in load(MARKETPLACE)["plugins"]:
            with self.subTest(plugin=entry["name"]):
                self.assertNotIn("version", entry)

    def test_plugin_manifests_have_no_version(self):
        for entry in load(MARKETPLACE)["plugins"]:
            manifest = ROOT / entry["source"] / ".claude-plugin/plugin.json"
            with self.subTest(plugin=entry["name"]):
                self.assertNotIn("version", load(manifest))


class ReadOnlyJobRunner(unittest.TestCase):
    def test_job_runner_declares_no_write_tool(self):
        frontmatter = re.match(
            r"---\n(.*?)\n---\n", JOB_RUNNER.read_text(encoding="utf-8"), re.DOTALL
        )
        if frontmatter is None:
            self.fail("job-runner.md has no frontmatter")
        tools = re.search(r"^tools:(.*)$", frontmatter[1], re.MULTILINE)
        if tools is None:
            self.fail("job-runner lists no tools, so it inherits all")
        declared = {tool.strip() for tool in tools[1].split(",") if tool.strip()}
        self.assertTrue(declared, "job-runner's tools line is empty")
        self.assertFalse(declared & WRITE_TOOLS)


if __name__ == "__main__":
    unittest.main()
