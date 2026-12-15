"""Offline tests for plugins/repo-maintenance/assets/maintenance-r-advisories.py.

The fixture records copy the shape of the OSV CRAN dump (R Consortium advisory database):
readxl RSEC-2023-0/1/2 are real ranges, widgetframe RSEC-2026-0 has no fixed version.

Run: python3 -m unittest tests/test_r_advisories.py
"""

from __future__ import annotations

import email.message
import importlib.util
import json
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from unittest import mock

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "plugins/repo-maintenance/assets/maintenance-r-advisories.py"
)
spec = importlib.util.spec_from_file_location("r_advisories", SCRIPT)
assert spec is not None and spec.loader is not None
adv_mod = importlib.util.module_from_spec(spec)
sys.modules["r_advisories"] = adv_mod  # dataclasses resolve the module by name
spec.loader.exec_module(adv_mod)


def record(rsec_id: str, package: str, events: list[dict], **extra) -> dict:
    return {
        "id": rsec_id,
        "summary": f"{package} advisory",
        "upstream": [f"CVE-{rsec_id}"],
        "affected": [
            {
                "package": {"name": package, "ecosystem": "CRAN"},
                "ranges": [{"type": "ECOSYSTEM", "events": events}],
            }
        ],
        **extra,
    }


RECORDS = [
    record("RSEC-2023-0", "readxl", [{"introduced": "0.1.0"}, {"fixed": "1.1.0"}]),
    record("RSEC-2023-1", "readxl", [{"introduced": "0.1.0"}, {"fixed": "1.3.0"}]),
    record("RSEC-2023-2", "readxl", [{"introduced": "1.4.1"}, {"fixed": "1.4.2"}]),
    record("RSEC-2026-0", "widgetframe", [{"introduced": "0.1.0"}]),
    record("RSEC-2026-1", "png", [{"introduced": "0.1-3"}, {"fixed": "0.1-9"}]),
]


def dump_bytes(records: list[dict]) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for rec in records:
            zf.writestr(f"{rec['id']}.json", json.dumps(rec))
    return buf.getvalue()


def flagged_ids(description: str, records: list[dict] = RECORDS) -> set[str]:
    advisories, _ = adv_mod.load_advisories(dump_bytes(records))
    deps = adv_mod.new_deps.r_dep_entries(description)
    return {m.advisory.id for m in adv_mod.check(deps, advisories) if m.admitted}


class Versions(unittest.TestCase):
    def test_dash_counts_as_dot(self):
        self.assertEqual(adv_mod.parse_version("1.2.2-2", "x"), (1, 2, 2, 2))
        self.assertEqual(adv_mod.parse_version("0.1-3", "x"), (0, 1, 3))

    def test_non_version_is_not_checked(self):
        with self.assertRaises(adv_mod.NotChecked):
            adv_mod.parse_version("1.0.0.9000-dev", "x")


class Constraints(unittest.TestCase):
    def test_lower_bounds(self):
        self.assertEqual(
            flagged_ids("Imports: readxl (>= 1.0.0)"),
            {"RSEC-2023-0", "RSEC-2023-1", "RSEC-2023-2"},
        )
        # fixed is exclusive: 1.1.0 is no longer affected by RSEC-2023-0.
        self.assertEqual(
            flagged_ids("Imports: readxl (>= 1.1.0)"), {"RSEC-2023-1", "RSEC-2023-2"}
        )
        self.assertEqual(flagged_ids("Imports: readxl (> 1.3.0)"), {"RSEC-2023-2"})
        self.assertEqual(flagged_ids("Imports: readxl (>= 1.4.2)"), set())

    def test_no_constraint_admits_every_affected_version(self):
        self.assertEqual(
            flagged_ids("Suggests: readxl"),
            {"RSEC-2023-0", "RSEC-2023-1", "RSEC-2023-2"},
        )

    def test_exact_and_upper_bounds(self):
        self.assertEqual(flagged_ids("Imports: readxl (== 1.4.1)"), {"RSEC-2023-2"})
        self.assertEqual(flagged_ids("Imports: readxl (== 1.4.2)"), set())
        self.assertEqual(flagged_ids("Imports: readxl (< 0.1.0)"), set())
        self.assertEqual(
            flagged_ids("Imports: readxl (<= 0.1.0)"), {"RSEC-2023-0", "RSEC-2023-1"}
        )

    def test_dashed_versions_compare_like_r(self):
        self.assertEqual(flagged_ids("Imports: png (>= 0.1-8)"), {"RSEC-2026-1"})
        self.assertEqual(flagged_ids("Imports: png (>= 0.1.9)"), set())

    def test_range_without_fix_affects_every_later_version(self):
        self.assertEqual(flagged_ids("Imports: widgetframe (>= 99.0)"), {"RSEC-2026-0"})

    def test_base_packages_and_unrelated_packages_are_not_matched(self):
        self.assertEqual(flagged_ids("Imports: stats, cli (>= 3.0.0)"), set())


class Advisories(unittest.TestCase):
    def test_withdrawn_record_is_ignored(self):
        withdrawn = record(
            "RSEC-2099-0",
            "cli",
            [{"introduced": "0"}],
            withdrawn="2099-01-01T00:00:00Z",
        )
        self.assertEqual(flagged_ids("Imports: cli", [*RECORDS, withdrawn]), set())

    def test_versions_list_without_ranges(self):
        listed = record("RSEC-2099-1", "cli", [])
        listed["affected"][0]["ranges"] = []
        listed["affected"][0]["versions"] = ["1.0.0", "1.1.0"]
        self.assertEqual(
            flagged_ids("Imports: cli (>= 1.1.0)", [listed]), {"RSEC-2099-1"}
        )
        self.assertEqual(flagged_ids("Imports: cli (> 1.1.0)", [listed]), set())

    def test_unknown_event_is_reported_not_dropped(self):
        odd = record("RSEC-2099-2", "cli", [{"introduced": "0"}, {"limit": "2.0.0"}])
        advisories, _ = adv_mod.load_advisories(dump_bytes([odd]))
        deps = adv_mod.new_deps.r_dep_entries("Imports: cli")
        [match] = adv_mod.check(deps, advisories)
        self.assertFalse(match.admitted)
        self.assertIn("range event", match.not_checked)
        self.assertTrue(adv_mod.describe(match).startswith("NOT CHECKED"))

    def test_unknown_operator_is_reported_not_dropped(self):
        advisories, _ = adv_mod.load_advisories(dump_bytes(RECORDS))
        deps = adv_mod.new_deps.r_dep_entries("Imports: readxl (~= 1.0)")
        matches = adv_mod.check(deps, advisories)
        self.assertEqual(len(matches), 3)
        self.assertTrue(all(m.not_checked for m in matches))

    def test_empty_dump_is_an_error(self):
        with self.assertRaises(ValueError):
            adv_mod.load_advisories(dump_bytes([]))


class Main(unittest.TestCase):
    def run_main(
        self, description: str, *extra: str, encoding: str = "utf-8"
    ) -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory() as tmp:
            desc = Path(tmp) / "DESCRIPTION"
            desc.write_text(description, encoding=encoding)
            dump = Path(tmp) / "all.zip"
            dump.write_bytes(dump_bytes(RECORDS))
            out, err = StringIO(), StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = adv_mod.main(
                    ["--description", str(desc), "--osv-dump", str(dump), *extra]
                )
        return code, out.getvalue(), err.getvalue()

    def test_flag_names_the_fix(self):
        code, out, _ = self.run_main(
            "Package: p\nImports: readxl (>= 1.3.0), widgetframe\n"
        )
        self.assertEqual(code, 0)
        self.assertIn("raise the lower bound: readxl (>= 1.4.2)", out)
        self.assertIn("no fixed version for an admitted range", out)
        self.assertIn("ok           Imports: readxl (>= 1.3.0) - RSEC-2023-0", out)

    def test_latin1_description_is_audited(self):
        # R and CRAN accept `Encoding: latin1`; only the author name is non-ASCII (#125).
        code, out, _ = self.run_main(
            "Package: p\nAuthor: J\u00f6rg\nEncoding: latin1\nImports: readxl (>= 1.3.0)\n",
            encoding="latin-1",
        )
        self.assertEqual(code, 0)
        self.assertIn("raise the lower bound: readxl (>= 1.4.2)", out)

    def test_no_advisory_says_so(self):
        code, out, _ = self.run_main("Package: p\nImports: cli\n")
        self.assertEqual(code, 0)
        self.assertIn("No published advisory for any DESCRIPTION entry.", out)

    def test_download_failure_checks_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            desc = Path(tmp) / "DESCRIPTION"
            desc.write_text("Package: p\nImports: readxl\n", encoding="utf-8")
            out, err = StringIO(), StringIO()
            blocked = urllib.error.HTTPError(
                adv_mod.OSV_CRAN_DUMP_URL,
                403,
                "Forbidden",
                email.message.Message(),
                None,
            )
            with (
                mock.patch.object(
                    adv_mod.urllib.request, "urlopen", side_effect=blocked
                ),
                redirect_stdout(out),
                redirect_stderr(err),
            ):
                code = adv_mod.main(["--description", str(desc)])
        self.assertEqual(code, 6)
        self.assertIn("Nothing was checked", err.getvalue())
        self.assertIn("403", err.getvalue())
        self.assertEqual(out.getvalue(), "")

    def test_corrupt_dump_checks_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            desc = Path(tmp) / "DESCRIPTION"
            desc.write_text("Package: p\nImports: readxl\n", encoding="utf-8")
            dump = Path(tmp) / "all.zip"
            dump.write_bytes(b"not a zip")
            err = StringIO()
            with redirect_stdout(StringIO()), redirect_stderr(err):
                code = adv_mod.main(
                    ["--description", str(desc), "--osv-dump", str(dump)]
                )
        self.assertEqual(code, 3)
        self.assertIn("BadZipFile", err.getvalue())

    def test_record_that_is_not_an_object_checks_nothing(self):
        # A record must be a JSON object; anything else is "not a zip of OSV records" (#414).
        cases = {
            "record is a list": [1, 2],
            "package is a list": {"id": "X", "affected": [{"package": []}]},
            "affected is a string": {"id": "X", "affected": "oops"},
        }
        for name, rec in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                desc = Path(tmp) / "DESCRIPTION"
                desc.write_text("Package: p\nImports: dplyr\n", encoding="utf-8")
                dump = Path(tmp) / "all.zip"
                with zipfile.ZipFile(dump, "w") as zf:
                    zf.writestr("X.json", json.dumps(rec))
                out, err = StringIO(), StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = adv_mod.main(
                        ["--description", str(desc), "--osv-dump", str(dump)]
                    )
                self.assertEqual(code, 3)
                self.assertIn(
                    "not checked: OSV CRAN advisories not loaded", err.getvalue()
                )
                self.assertIn("Nothing was checked", err.getvalue())
                self.assertEqual(out.getvalue(), "")

    def run_download(self, urlopen: mock.Mock) -> tuple[int, str, str]:
        """main() without --osv-dump, the download replaced by `urlopen`."""
        with tempfile.TemporaryDirectory() as tmp:
            desc = Path(tmp) / "DESCRIPTION"
            desc.write_text("Package: p\nImports: readxl\n", encoding="utf-8")
            out, err = StringIO(), StringIO()
            with (
                mock.patch.object(adv_mod.urllib.request, "urlopen", urlopen),
                redirect_stdout(out),
                redirect_stderr(err),
            ):
                code = adv_mod.main(["--description", str(desc)])
        return code, out.getvalue(), err.getvalue()

    def test_dns_failure_blocks(self):
        dns = urllib.error.URLError(OSError(-2, "Name or service not known"))
        code, out, err = self.run_download(mock.Mock(side_effect=dns))
        self.assertEqual(code, 6)
        self.assertIn("blocked: OSV CRAN dump unreachable", err)
        self.assertIn("URLError", err)
        self.assertEqual(out, "")

    def test_connection_cut_while_reading_blocks(self):
        cut = mock.MagicMock()
        incomplete = adv_mod.http.client.IncompleteRead(b"")
        cut.__enter__.return_value.read.side_effect = incomplete
        code, _, err = self.run_download(mock.Mock(return_value=cut))
        self.assertEqual(code, 6)
        self.assertIn("IncompleteRead", err)

    def test_missing_local_dump_is_unreadable_not_blocked(self):
        # A local --osv-dump is not a data source the environment failed to reach.
        with tempfile.TemporaryDirectory() as tmp:
            desc = Path(tmp) / "DESCRIPTION"
            desc.write_text("Package: p\nImports: readxl\n", encoding="utf-8")
            missing = Path(tmp) / "all.zip"
            err = StringIO()
            with redirect_stdout(StringIO()), redirect_stderr(err):
                code = adv_mod.main(
                    ["--description", str(desc), "--osv-dump", str(missing)]
                )
        self.assertEqual(code, 3)
        self.assertIn("FileNotFoundError", err.getvalue())

    def test_docstring_points_to_the_plugin_wide_table(self):
        assert adv_mod.__doc__ is not None  # narrows str | None for ty
        self.assertIn(
            'Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md',
            adv_mod.__doc__,
        )


class PluginReadme(unittest.TestCase):
    """The README says how the scanner reaches the R helpers (issue #384)."""

    def test_scanner_runs_the_advisory_check_which_imports_new_deps(self):
        root = Path(__file__).resolve().parents[1]
        readme = " ".join(
            (root / "plugins/repo-maintenance/README.md")
            .read_text(encoding="utf-8")
            .split()
        )
        self.assertIn(
            "`scripts/maintenance-r-advisories.py`, which it runs; "
            "that imports `scripts/maintenance-new-deps.py`,",
            readme,
        )
        self.assertNotIn("`scripts/maintenance-new-deps.py`, which it imports", readme)
        # The facts the sentence states: the scanner runs the check as a subprocess,
        # the check loads new-deps from its own directory. The deps-audit job lives in the
        # sibling the scanner sources (#380).
        scan = (
            root
            / "plugins/repo-maintenance/assets/maintenance-scan-update-automation.sh"
        ).read_text(encoding="utf-8")
        self.assertIn('python3 "$SCRIPT_DIR/maintenance-r-advisories.py"', scan)
        self.assertIn(
            'Path(__file__).with_name("maintenance-new-deps.py")',
            SCRIPT.read_text(encoding="utf-8"),
        )


if __name__ == "__main__":
    unittest.main()
