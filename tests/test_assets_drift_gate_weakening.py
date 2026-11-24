"""Offline tests for the asset-drift reference on gate-weakening hunks (#201).

In a target repo, asset-drift is the only check on a copied CI gate. For an `adapted` or
`unknown` workflow copy, its report must name every hunk that stops the gate from
blocking, apart from the rest of the diff, and recommend the plugin's version for it -
while the job keeps its output, cooldown and its rule never to overwrite such a copy.

Run: python3 -m unittest tests/test_assets_drift_gate_weakening.py
"""

from __future__ import annotations

import unittest

from tests.asset_support import PLUGIN

JOBS = PLUGIN / "skills/maintenance-run/references/jobs.md"
TEMPLATE = PLUGIN / "assets/MAINTENANCE.template.md"


def section(text: str, heading: str) -> str:
    """Return the jobs.md section from `heading` up to the next `---` rule."""
    start = text.index(heading)
    end = text.find("\n---\n", start)
    return text[start : end if end != -1 else len(text)]


def paragraph(text: str, lead: str) -> str:
    """Return the block from the bold `lead` to the next bold lead, whitespace-folded.

    `text` keeps its line breaks: a bold lead opens a line after a blank line, so the
    block ends there. Bold text inside the block, or its bullet list, does not end it.
    """
    start = text.index(lead)
    end = text.find("\n\n**", start + len(lead))
    return " ".join(text[start : end if end != -1 else len(text)].split())


class GateWeakeningReference(unittest.TestCase):
    def setUp(self) -> None:
        raw = section(JOBS.read_text("utf-8"), "## 8 - asset-drift")
        self.section = " ".join(raw.split())
        self.weakening = paragraph(raw, "**Gate-weakening hunks.**")
        self.do_not = paragraph(raw, "**Do not:**")

    def test_applies_to_adapted_and_unknown_ci_workflows(self):
        self.assertIn(
            "`adapted` or `unknown` copy of a workflow from `assets/ci/`",
            self.weakening,
        )

    def test_names_every_kind_of_weakening(self):
        for marker in (
            "a dropped job",  # dropped job
            "`if: false`",  # disabled job or step
            "a dropped `pull_request` trigger",  # gate no longer runs on PRs
            "`pr:` trigger",  # same for Azure
            "`continue-on-error: true`",
            "`continueOnError: true`",
            "`|| true`",
            "a changed blocking flag or exit code",
            "`--mode block` turned into `--mode report`",
            "`quit(status = 1)` into `quit(status = 0)`",
            "a dropped `set -e` in an Azure `script` step",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.weakening)

    def test_legitimate_adaptation_is_not_a_weakening(self):
        # Dropping the R job from a Python-only repo stays an adaptation to keep.
        self.assertIn(
            "unless it checks a language the repo does not have", self.weakening
        )
        self.assertIn("`r-lint` dropped from a Python-only repo", self.weakening)

    def test_report_names_those_hunks_separately_and_recommends_the_plugin(self):
        self.assertIn(
            "lists these hunks under their own heading per copy", self.weakening
        )
        self.assertIn("apart from the rest of the", self.weakening)
        self.assertIn(
            "recommends taking the plugin's version for each of them", self.weakening
        )
        self.assertIn("whatever it recommends for the rest", self.weakening)

    def test_job_keeps_output_cooldown_and_never_overwrites(self):
        self.assertIn(
            "(scanner: yes, output: PR or report, cooldown 30d)", self.section
        )
        self.assertIn(
            "never overwrites the copy, not even for these hunks", self.weakening
        )
        self.assertIn("overwrite an `adapted` or `unknown` copy", self.do_not)
        template = TEMPLATE.read_text("utf-8")
        self.assertIn("| 8 | `asset-drift` | yes | PR or report | 30d |", template)


if __name__ == "__main__":
    unittest.main()
