"""The sunset condition measures yield per job, not usage (#151).

The former condition (fewer than four runs or no merged maintenance PR) was met in every
repo before its first review and could no longer fail. The catalog and the template must
carry the same yield rule, and the rule must be able to retire a job on real run records.

Run: python3 -m unittest tests/test_runs_sunset.py
"""

from __future__ import annotations

import datetime as dt
import re
import unittest
from collections import defaultdict

from tests.asset_support import PLUGIN, ROOT, TEMPLATE

CATALOG = ROOT / "MAINTENANCE.md"
README = PLUGIN / "README.md"
RUNS = ROOT / "maintenance/runs"
OLD_WORDING = "fewer than four runs"
# The records the issue was judged on; later runs must not change this test's verdict.
SNAPSHOT = dt.date(2026, 11, 15)
LAST_RUNS = 3
NO_FINDINGS = re.compile(r"report \(0 findings\)")
FIELD = re.compile(r"^- (date|job|output): (.*)$", re.MULTILINE)


def run_records() -> list[dict[str, str]]:
    return [
        dict(FIELD.findall(path.read_text(encoding="utf-8")))
        for path in sorted(RUNS.glob("*.md"))
    ]


def sunset_section(text: str) -> str:
    match = re.search(
        r"^## Sunset condition\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL
    )
    if match is None:
        raise AssertionError("no '## Sunset condition' section")
    return match[1].strip()


class SameWording(unittest.TestCase):
    def test_catalog_matches_template(self):
        self.assertEqual(
            sunset_section(CATALOG.read_text(encoding="utf-8")),
            sunset_section(TEMPLATE.read_text(encoding="utf-8")),
        )

    def test_old_usage_rule_is_gone(self):
        for path in (CATALOG, TEMPLATE, README):
            with self.subTest(path=path.name):
                text = sunset_section(path.read_text(encoding="utf-8"))
                self.assertNotIn(OLD_WORDING, text.lower())
                self.assertIn("yield", text)
                self.assertIn("last", text)


class RuleCanFail(unittest.TestCase):
    def test_a_job_without_yield_is_retired_on_todays_records(self):
        # A report with 0 findings files no issue and is no change PR, so its yield is
        # zero without looking anything up on GitHub.
        runs = defaultdict(list)
        for record in run_records():
            if dt.date.fromisoformat(record["date"]) <= SNAPSHOT:
                runs[record["job"]].append(record)
        retired = sorted(
            job
            for job, records in runs.items()
            if all(
                NO_FINDINGS.fullmatch(record["output"])
                for record in sorted(records, key=lambda r: r["date"])[-LAST_RUNS:]
            )
        )
        self.assertTrue(retired, "no job fails the yield rule on the snapshot")
        self.assertIn("test-flakiness", retired)


if __name__ == "__main__":
    unittest.main()
