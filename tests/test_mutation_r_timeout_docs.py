"""The R mutation backend's timeout rule is documented where the contract lives (#344).

muttest's timeout is one budget for the whole call, so the R backend treats a mutant timeout
as a failed run (exit 11, `[not checked]`) and always reports `count timeout 0`, unlike the
Python and Bash backends, which count each timed-out mutant. test/maintenance-mutation-r.bats
pins the behaviour; this test pins that the backend contract comment at the top of
maintenance-scan-mutation.sh and the mutation-survivors entry of references/jobs.md say so.

Run: python3 -m unittest tests/test_mutation_r_timeout_docs.py
"""

from __future__ import annotations

import re
import unittest

from tests.asset_support import PLUGIN

SCANNER = PLUGIN / "assets/maintenance-scan-mutation.sh"
JOBS = PLUGIN / "skills/maintenance-run/references/jobs.md"
R_DRIVER = PLUGIN / "assets/maintenance-mutation-r.R"


def normalized(text: str) -> str:
    """Text with comment markers and line breaks folded into single spaces."""
    text = re.sub(r"^#\s?", "", text, flags=re.MULTILINE)
    return re.sub(r"\s+", " ", text)


def contract_comment() -> str:
    """The leading comment block of the scanner, up to its first non-comment line."""
    lines = []
    for line in SCANNER.read_text("utf-8").splitlines()[1:]:
        if not line.startswith("#"):
            break
        lines.append(line)
    return normalized("\n".join(lines))


def mutation_entry() -> str:
    text = JOBS.read_text("utf-8")
    match = re.search(
        r"^## mutation-survivors\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL
    )
    assert match is not None, "no ## mutation-survivors entry in references/jobs.md"
    return normalized(match.group(1))


class RTimeoutDocumented(unittest.TestCase):
    def assert_documents_rule(self, text: str, where: str) -> None:
        self.assertIn("R backend treats a timeout as a failed run", text, where)
        self.assertIn("count timeout 0", text, where)
        self.assertIn("whole call", text, where)

    def test_backend_contract_comment(self):
        text = contract_comment()
        self.assert_documents_rule(text, "contract comment")
        self.assertIn("exits 11 ([not checked])", text)

    def test_jobs_md_mutation_survivors_entry(self):
        text = mutation_entry()
        self.assert_documents_rule(text, "jobs.md mutation-survivors")
        self.assertIn("[not checked] r: run budget exhausted", text)

    def test_jobs_md_names_the_drivers_reason(self):
        # The jobs.md line quotes the reason the R driver prints; a reworded reason must
        # update the documentation too.
        self.assertIn(
            "run budget exhausted: a mutant timed out", R_DRIVER.read_text("utf-8")
        )


if __name__ == "__main__":
    unittest.main()
