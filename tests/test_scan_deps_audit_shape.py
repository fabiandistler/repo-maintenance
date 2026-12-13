"""The deps-audit job is one function with shared status helpers (#380).

The scanner's deps-audit arm only calls deps_audit, which lives in the sourced sibling
maintenance-scan-update-automation.sh. Every check there maps its exit status through
check_status, and every guard against an adapted sibling goes through sibling_has: a fix to
either lands in one place. The behaviour is in test/maintenance-scan-deps-audit.bats.

Run: python3 -m unittest tests/test_scan_deps_audit_shape.py
"""

from __future__ import annotations

import re
import unittest

from tests.asset_support import ROOT

ASSETS = ROOT / "plugins/repo-maintenance/assets"
SCANNER = (ASSETS / "maintenance-scan.sh").read_text(encoding="utf-8")
SIBLING = (ASSETS / "maintenance-scan-update-automation.sh").read_text(encoding="utf-8")


def deps_audit_body() -> str:
    match = re.search(
        r"^deps_audit\(\) \{\n(.*?)^\}\n", SIBLING, re.MULTILINE | re.DOTALL
    )
    assert match, "no deps_audit() in maintenance-scan-update-automation.sh"
    return match.group(1)


class DepsAuditShape(unittest.TestCase):
    def test_arm_is_one_line_calling_deps_audit(self):
        # The first deps-audit) arm sources the sibling; the job arm is the second.
        arms = re.findall(r"^  deps-audit\) (?!source ).*$", SCANNER, re.MULTILINE)
        self.assertEqual(
            arms,
            ['  deps-audit) sibling_has "deps-audit" 380 deps_audit && deps_audit ;;'],
        )

    def test_exit_statuses_go_through_check_status(self):
        body = deps_audit_body()
        self.assertEqual(body.count("check_status $?"), 6)
        # The one case left maps dependabot_check's result to a message, not an outcome.
        self.assertEqual(body.count("case $?"), 1)
        self.assertNotRegex(body, r"\|\|\s*(blocked|skip|not_checked)\b")
        self.assertNotIn("status=$?", body)

    def test_sibling_guard_is_one_helper(self):
        self.assertEqual(SCANNER.count("declare -F"), 1)
        self.assertEqual(SCANNER.count("predates #"), 1)
        self.assertNotIn("declare -F", SIBLING)
        self.assertNotIn("predates #", SIBLING)
        self.assertEqual(deps_audit_body().count("sibling_has "), 2)

    def test_scripts_copy_is_the_asset(self):
        for name in ("maintenance-scan.sh", "maintenance-scan-update-automation.sh"):
            with self.subTest(name=name):
                vendored = ROOT / "scripts" / name
                self.assertEqual(vendored.resolve(), (ASSETS / name).resolve())


if __name__ == "__main__":
    unittest.main()
