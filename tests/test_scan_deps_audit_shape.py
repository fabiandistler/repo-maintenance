"""The deps-audit job is one function with shared status helpers (#380).

The scanner's deps-audit arm only calls deps_audit, which lives in the sourced sibling
maintenance-scan-update-automation.sh. Every check there maps its exit status through
check_status, and every guard against an adapted sibling goes through sibling_has: a fix to
either lands in one place. The behaviour is in test/maintenance-scan-deps-audit.bats.

Run: python3 -m unittest tests/test_scan_deps_audit_shape.py
"""

from __future__ import annotations

import re
import subprocess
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


def scanner_function(name: str) -> str:
    match = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", SCANNER, re.MULTILINE | re.DOTALL)
    assert match, f"no {name}() in maintenance-scan.sh"
    return match.group(0)


def run_check_status(*args: str) -> str:
    script = "\n".join(
        [
            "NOT_CHECKED=() BLOCKED=()",
            scanner_function("not_checked"),
            scanner_function("blocked"),
            "skip() { printf '[skipped] %s\\n' \"$1\"; }",
            scanner_function("check_status"),
            'check_status "$@"',
        ]
    )
    result = subprocess.run(
        ["bash", "-c", script, "bash", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


class CheckStatusOutcomes(unittest.TestCase):
    def test_known_outcomes(self):
        self.assertEqual(run_check_status("3", "c", "3=pass"), "")
        self.assertEqual(run_check_status("0", "c", "*=blocked:x"), "")
        self.assertEqual(
            run_check_status("2", "c", "*=blocked:x {status}"), "[blocked] c: x 2\n"
        )
        self.assertEqual(run_check_status("2", "c", "2|5=skip"), "[skipped] c\n")

    def test_unmatched_failure_is_not_checked(self):
        self.assertEqual(
            run_check_status("4", "c", "3=blocked:x"),
            "[not checked] c: unexpected exit status 4\n",
        )

    def test_unknown_outcome_is_not_checked(self):
        # A mistyped rule must not turn a failing check into a silent pass.
        for rule in ("6=block:unreachable", "*=notchecked:bug"):
            with self.subTest(rule=rule):
                outcome = rule.split("=")[1].split(":")[0]
                self.assertEqual(
                    run_check_status("6", "c", rule),
                    f"[not checked] c: check_status: unknown outcome '{outcome}' for exit 6\n",
                )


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
