"""This repo's catalog points a run at the scanner notes that #366 moved out of it.

`docs/maintenance-scanners.md` says which scanners cover nothing here and treats exit 3 and
`[skipped]` as no coverage. A run reaches it only through the link in `MAINTENANCE.md`.

Run: python3 -m unittest tests/test_docs_scanner_notes.py
"""

from __future__ import annotations

import unittest

from tests.asset_support import ROOT
from tests.test_docs_coverage import section

SCANNER_NOTES = "docs/maintenance-scanners.md"


class ScannerNotesPointer(unittest.TestCase):
    def test_catalog_links_the_scanner_notes(self):
        catalog = (ROOT / "MAINTENANCE.md").read_text(encoding="utf-8")
        notes = section(catalog, "Notes on the scanners in this repository")
        self.assertIn(f"]({SCANNER_NOTES})", notes)
        self.assertTrue((ROOT / SCANNER_NOTES).is_file())


if __name__ == "__main__":
    unittest.main()
