"""Guards the zizmor pin in the shipped maintenance-gate template (#71).

Without a `version` input, zizmor-action runs whatever it treats as `latest`, so an
action bump silently moves zizmor and new audits can turn consumer gates red. The
template must pass an exact X.Y.Z, which deps-audit then tracks.

Run: python3 -m unittest tests/test_gate_template.py
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "plugins/repo-maintenance/assets/ci/github-maintenance-gate.yml"


def zizmor_step(workflow: str) -> str:
    """The zizmor-action step: its `uses:` line up to the next step or job."""
    match = re.search(
        r"^(\s*)(?:- )?uses: zizmorcore/zizmor-action@.*?(?=^\s*- |^\S|^  \S|\Z)",
        workflow,
        flags=re.MULTILINE | re.DOTALL,
    )
    if match is None:
        raise AssertionError(f"no zizmorcore/zizmor-action step in {GATE.name}")
    return match.group(0)


class ZizmorVersionPinned(unittest.TestCase):
    def test_zizmor_step_pins_an_exact_version(self):
        step = zizmor_step(GATE.read_text(encoding="utf-8"))
        self.assertRegex(step, r"(?m)^\s+version: ['\"]?\d+\.\d+\.\d+['\"]?\s*$")


if __name__ == "__main__":
    unittest.main()
