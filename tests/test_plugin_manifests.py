"""Guards the plugin's update path (#72).

Claude Code computes an installed plugin's version from `plugin.json` first, then from
the marketplace entry, and only falls back to the commit SHA when neither sets
`version`. A pinned `version` that is not bumped keeps every user on the cached copy,
so neither manifest may declare one: users then track commits.

Run: python3 -m unittest tests/test_plugin_manifests.py
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKETPLACE = ROOT / ".claude-plugin/marketplace.json"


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


if __name__ == "__main__":
    unittest.main()
