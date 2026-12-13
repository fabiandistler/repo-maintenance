"""The run fixtures of the maintenance-run content eval name every template job (#363).

A job missing from a `runs.txt` never ran in the case's repo, so it scores `inf` and the
run picks it instead of the job the case expects.

Run: python3 -m unittest tests/test_eval_runs.py
"""

from __future__ import annotations

import unittest

from tests.asset_support import ROOT, TEMPLATE, catalog

FIXTURES = ROOT / "docs/evals/maintenance-run/fixtures"


class RunsFixtures(unittest.TestCase):
    def test_every_runs_file_names_each_template_job_once(self):
        jobs = sorted(
            catalog.parse_catalog(TEMPLATE.read_text(encoding="utf-8"), "template").rows
        )
        files = sorted(FIXTURES.rglob("runs.txt"))
        self.assertTrue(files, "no runs.txt under the eval fixtures")
        for path in files:
            named = [
                line.split()[0]
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            with self.subTest(file=path.relative_to(ROOT).as_posix()):
                self.assertEqual(sorted(named), jobs)


if __name__ == "__main__":
    unittest.main()
