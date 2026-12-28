"""Offline tests: the prek-hooks skill describes the pins its fragments ship (#464).

Run: python3 -m unittest tests/test_prek_hooks_pins.py
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "plugins/repo-maintenance/skills/prek-hooks"
PYTHON_HOOKS = SKILL_DIR / "references/fragments/python.yaml"
SKILL = SKILL_DIR / "SKILL.md"
DECISIONS = SKILL_DIR / "references/decisions.md"
OWN_CONFIG = ROOT / ".pre-commit-config.yaml"


def hook_rev(config: str, repo_url: str) -> str:
    """The `rev:` on the line after `- repo: REPO_URL`."""
    match = re.search(
        rf"^\s*- repo: {re.escape(repo_url)}\s*\n\s*rev: (\S+)\s*$",
        config,
        flags=re.MULTILINE,
    )
    if match is None:
        raise AssertionError(f"no rev for {repo_url}")
    return match.group(1)


TY_REPO = "https://github.com/astral-sh/ty-pre-commit"
RUFF_REPO = "https://github.com/astral-sh/ruff-pre-commit"


class TyPin(unittest.TestCase):
    def setUp(self):
        self.fragment = PYTHON_HOOKS.read_text(encoding="utf-8")

    def test_fragment_pins_a_stable_ty_release(self):
        rev = hook_rev(self.fragment, TY_REPO)
        self.assertEqual(rev, "v1.5.0")

    def test_no_shipped_text_calls_ty_pre_stable(self):
        for path in (PYTHON_HOOKS, DECISIONS, OWN_CONFIG):
            with self.subTest(path=path.name):
                stale = [
                    line
                    for line in path.read_text(encoding="utf-8").splitlines()
                    if "ty is at 0.0.x" in line
                ]
                self.assertEqual(stale, [])

    def test_skill_names_the_fragment_pins(self):
        listing = next(
            line
            for line in SKILL.read_text(encoding="utf-8").splitlines()
            if line.startswith("- `references/fragments/python.yaml`")
        )
        for repo_url in (RUFF_REPO, TY_REPO):
            with self.subTest(repo=repo_url):
                self.assertIn(f"`{hook_rev(self.fragment, repo_url)}`", listing)


if __name__ == "__main__":
    unittest.main()
