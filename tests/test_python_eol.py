"""Offline tests for plugins/repo-maintenance/assets/maintenance-python-eol.py.

Run: python3 -m unittest tests/test_python_eol.py
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "plugins/repo-maintenance/assets/maintenance-python-eol.py"
)
spec = importlib.util.spec_from_file_location("python_eol", SCRIPT)
assert spec is not None and spec.loader is not None
eol_mod = importlib.util.module_from_spec(spec)
sys.modules["python_eol"] = eol_mod  # dataclasses resolve the module by name
spec.loader.exec_module(eol_mod)

EOL_FIXTURE = {
    "result": {
        "releases": [
            {"name": "3.15", "isEol": False, "eolFrom": "2031-10-31"},
            {"name": "3.11", "isEol": False, "eolFrom": "2027-10-31"},
            {"name": "3.10", "isEol": True, "eolFrom": "2026-10-01"},
            {"name": "3.9", "isEol": True, "eolFrom": "2025-10-31"},
        ]
    }
}


class LowerBound(unittest.TestCase):
    def test_specifiers(self):
        cases = {
            ">=3.10": "3.10",
            ">=3.11,<3.16": "3.11",
            "~=3.10": "3.10",
            "==3.11.*": "3.11",
            ">3.9": "3.9",
            ">=3.9, !=3.10.*": "3.9",
            "<3.14": None,
            ">=3": "3.0",
        }
        for spec_str, expected in cases.items():
            with self.subTest(spec=spec_str):
                self.assertEqual(eol_mod.lower_bound(spec_str), expected)


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / "eol.json"
        self.data.write_text(json.dumps(EOL_FIXTURE), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, mode: str, data: str | None = None) -> tuple[int, str]:
        out = StringIO()
        with redirect_stdout(out):
            code = eol_mod.main(
                [
                    "--mode",
                    mode,
                    "--root",
                    str(self.root),
                    "--eol-data",
                    data or str(self.data),
                ]
            )
        return code, out.getvalue()

    def write_pyproject(self, requires: str) -> None:
        (self.root / "pyproject.toml").write_text(
            f'[project]\nname = "x"\nrequires-python = "{requires}"\n', encoding="utf-8"
        )

    def test_eol_lower_bound_blocks(self):
        self.write_pyproject(">=3.10")
        code, out = self.run_script("block")
        self.assertEqual(code, 1)
        self.assertIn("::error file=pyproject.toml,line=3::", out)

    def test_eol_lower_bound_reports_without_failing(self):
        self.write_pyproject(">=3.10")
        code, out = self.run_script("report")
        self.assertEqual(code, 0)
        self.assertIn("::warning file=pyproject.toml", out)

    def test_supported_lower_bound_passes(self):
        self.write_pyproject(">=3.11")
        code, _ = self.run_script("block")
        self.assertEqual(code, 0)

    def test_conjunctive_lower_bounds_use_strongest_constraint(self):
        for requires in (">=3.9,>=3.11", ">=3.11,>=3.9", ">=3,>=3.11"):
            with self.subTest(requires=requires):
                self.write_pyproject(requires)
                code, out = self.run_script("block")
                self.assertEqual(code, 0)
                self.assertIn("No end-of-life Python version admitted.", out)

    def test_conjunctive_lower_bounds_still_block_eol(self):
        self.write_pyproject(">=3.9,>=3.10")
        code, out = self.run_script("block")
        self.assertEqual(code, 1)
        self.assertIn("still admits Python 3.10", out)

    def test_python_version_pin(self):
        (self.root / ".python-version").write_text(
            "cpython-3.9.18\n3.15\n", encoding="utf-8"
        )
        code, out = self.run_script("block")
        self.assertEqual(code, 1)
        self.assertIn("file=.python-version,line=1", out)
        self.assertNotIn("line=2", out)

    def test_no_python_files_passes(self):
        code, _ = self.run_script("block")
        self.assertEqual(code, 0)

    def test_bare_major_lower_bound_blocks(self):
        self.write_pyproject(">=3")
        code, out = self.run_script("block")
        self.assertEqual(code, 1)
        self.assertIn("still admits Python 3.10", out)

    def test_no_lower_bound_blocks(self):
        self.write_pyproject("<3.16")
        code, out = self.run_script("block")
        self.assertEqual(code, 1)
        self.assertIn("still admits Python 3.10", out)

    def test_missing_requires_python_blocks_like_no_lower_bound(self):
        (self.root / "pyproject.toml").write_text(
            '[build-system]\nrequires = ["hatchling"]\n\n[project]\nname = "x"\n',
            encoding="utf-8",
        )
        code, out = self.run_script("block")
        self.assertEqual(code, 1)
        self.assertIn("::error file=pyproject.toml,line=4::", out)
        self.assertIn("sets no requires-python", out)
        self.assertIn("including 3.10", out)
        self.assertIn("fix: add a supported lower bound", out)
        self.assertNotIn("No end-of-life Python version admitted.", out)

    def test_missing_requires_python_points_at_the_table_header(self):
        # A comment naming [project] above the table must not take the annotation.
        (self.root / "pyproject.toml").write_text(
            '# see [project] below\n\n[project]  # metadata\nname = "x"\n',
            encoding="utf-8",
        )
        code, out = self.run_script("block")
        self.assertEqual(code, 1)
        self.assertIn("::error file=pyproject.toml,line=3::", out)

    def test_dotted_key_project_falls_back_to_line_one(self):
        (self.root / "pyproject.toml").write_text(
            '# [project] is set below\nproject.name = "x"\n', encoding="utf-8"
        )
        code, out = self.run_script("block")
        self.assertEqual(code, 1)
        self.assertIn("::error file=pyproject.toml,line=1::", out)
        self.assertIn("sets no requires-python", out)

    def test_empty_requires_python_points_at_the_key(self):
        (self.root / "pyproject.toml").write_text(
            '[project]\nname = "x"\nrequires-python = ""\n', encoding="utf-8"
        )
        code, out = self.run_script("block")
        self.assertEqual(code, 1)
        self.assertIn("::error file=pyproject.toml,line=3::", out)
        self.assertIn('requires-python = "" still admits Python 3.10', out)
        self.assertNotIn("sets no requires-python", out)

    def test_missing_requires_python_reports_without_failing(self):
        (self.root / "pyproject.toml").write_text(
            '[project]\nname = "x"\n', encoding="utf-8"
        )
        code, out = self.run_script("report")
        self.assertEqual(code, 0)
        self.assertIn("::warning file=pyproject.toml,line=1::", out)

    def test_poetry_only_project_is_reported(self):
        (self.root / "pyproject.toml").write_text(
            '[tool.poetry]\nname = "x"\n\n[tool.poetry.dependencies]\npython = "^3.11"\n',
            encoding="utf-8",
        )
        code, out = self.run_script("block")
        self.assertEqual(code, 1)
        self.assertIn("::error file=pyproject.toml,line=1::", out)
        self.assertIn("no [project] table", out)
        self.assertIn("[tool.poetry.dependencies].python is not read", out)
        self.assertIn("mirroring the Poetry python bound", out)
        self.assertIn("Poetry 2 reads [project]", out)
        self.assertIn("including 3.10", out)
        code, out = self.run_script("report")
        self.assertEqual(code, 0)
        self.assertIn("::warning file=pyproject.toml", out)

    def test_pyproject_without_project_table_blocks(self):
        (self.root / "pyproject.toml").write_text(
            "[tool.ruff]\nline-length = 88\n", encoding="utf-8"
        )
        code, out = self.run_script("block")
        self.assertEqual(code, 1)
        self.assertIn("no [project] table", out)
        self.assertIn("fix: add a [project] table with name, version", out)
        self.assertIn('dynamic = ["version"]', out)
        self.assertNotIn("oetry", out)

    def test_bound_below_table_blocks(self):
        self.write_pyproject(">=3.4")
        code, out = self.run_script("block")
        self.assertEqual(code, 1)
        self.assertIn("still admits Python 3.10", out)

    def test_table_without_eol_entries_fails_block_mode(self):
        # Exit 3 (environment), not 6: the table arrived, re-running will not help.
        self.write_pyproject(">=3.10")
        empty = self.root / "empty.json"
        empty.write_text(json.dumps({"result": {"releases": []}}), encoding="utf-8")
        code, out = self.run_script("block", str(empty))
        self.assertEqual(code, 3)
        self.assertIn("Nothing was checked", out)

    def assert_wrong_shape_is_unreadable(self, table: object) -> None:
        """A table of the wrong JSON shape exits 3 in block mode, 0 with a warning in report."""
        self.write_pyproject(">=3.10")
        wrong = self.root / "wrong.json"
        wrong.write_text(json.dumps(table), encoding="utf-8")
        code, out = self.run_script("block", str(wrong))
        self.assertEqual(code, 3)
        self.assertIn("::error::maintenance-python-eol: EOL table not read", out)
        self.assertIn("Nothing was checked", out)
        code, out = self.run_script("report", str(wrong))
        self.assertEqual(code, 0)
        self.assertIn("::warning::maintenance-python-eol: EOL table not read", out)

    def test_v0_list_table_is_unreadable(self):
        self.assert_wrong_shape_is_unreadable([{"cycle": "3.10"}])

    def test_result_list_table_is_unreadable(self):
        self.assert_wrong_shape_is_unreadable({"result": []})

    def test_releases_of_strings_table_is_unreadable(self):
        self.assert_wrong_shape_is_unreadable({"result": {"releases": ["3.10"]}})

    def test_releases_object_table_is_unreadable(self):
        self.assert_wrong_shape_is_unreadable({"result": {"releases": {"3.10": {}}}})

    def test_eol_release_without_minor_version_name_is_unreadable(self):
        for name in (None, 310, "3"):
            with self.subTest(name=name):
                self.assert_wrong_shape_is_unreadable(
                    {"result": {"releases": [{"name": name, "isEol": True}]}}
                )

    def test_unreadable_table_fails_block_mode_only(self):
        # A local --eol-data is not a data source the environment failed to reach.
        self.write_pyproject(">=3.10")
        missing = str(self.root / "missing.json")
        code, out = self.run_script("block", missing)
        self.assertEqual(code, 3)
        self.assertIn("FileNotFoundError", out)
        self.assertEqual(self.run_script("report", missing)[0], 0)

    def run_download(self, mode: str, urlopen: mock.Mock) -> tuple[int, str]:
        """main() without --eol-data, the download replaced by `urlopen`."""
        self.write_pyproject(">=3.10")
        out = StringIO()
        with (
            mock.patch.object(eol_mod.urllib.request, "urlopen", urlopen),
            redirect_stdout(out),
        ):
            code = eol_mod.main(["--mode", mode, "--root", str(self.root)])
        return code, out.getvalue()

    def test_unreachable_table_blocks_in_block_mode_only(self):
        dns = urllib.error.URLError(OSError(-2, "Name or service not known"))
        code, out = self.run_download("block", mock.Mock(side_effect=dns))
        self.assertEqual(code, 6)
        self.assertIn(
            "::error::maintenance-python-eol: endoflife.date unreachable", out
        )
        self.assertIn("Nothing was checked", out)
        code, out = self.run_download("report", mock.Mock(side_effect=dns))
        self.assertEqual(code, 0)
        self.assertIn("::warning::", out)

    def test_connection_cut_while_reading_blocks(self):
        cut = mock.MagicMock()
        incomplete = eol_mod.http.client.IncompleteRead(b"")
        cut.__enter__.return_value.read.side_effect = incomplete
        code, out = self.run_download("block", mock.Mock(return_value=cut))
        self.assertEqual(code, 6)
        self.assertIn("IncompleteRead", out)

    def test_downloaded_table_in_unknown_format_is_unreadable_not_blocked(self):
        changed = mock.MagicMock()
        changed.__enter__.return_value.read.return_value = b'{"releases": []}'
        code, out = self.run_download("block", mock.Mock(return_value=changed))
        self.assertEqual(code, 3)
        self.assertIn("EOL table not read (KeyError", out)

    def test_docstring_points_to_the_plugin_wide_table(self):
        assert eol_mod.__doc__ is not None  # narrows str | None for ty
        self.assertIn(
            'Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md',
            eol_mod.__doc__,
        )


if __name__ == "__main__":
    unittest.main()
