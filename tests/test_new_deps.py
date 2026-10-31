"""Offline tests for plugins/repo-maintenance/assets/maintenance-new-deps.py.

Run: python3 -m unittest tests/test_new_deps.py
"""

from __future__ import annotations

import contextlib
import importlib.util
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "plugins/repo-maintenance/assets/maintenance-new-deps.py"
)
spec = importlib.util.spec_from_file_location("new_deps", SCRIPT)
assert spec is not None and spec.loader is not None
new_deps_mod = importlib.util.module_from_spec(spec)
sys.modules["new_deps"] = new_deps_mod  # dataclasses resolve the module by name
spec.loader.exec_module(new_deps_mod)


class BaseRevision(unittest.TestCase):
    def test_base_missing_from_the_clone_is_environment_not_usage(self):
        # A shallow checkout lacks the base commit: exit 3, not 2 (#97).
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True)  # nosec B603 B607
            err = StringIO()
            with contextlib.chdir(tmp), contextlib.redirect_stderr(err):
                code = new_deps_mod.main(["--base", "0" * 40])
        self.assertEqual(code, 3)
        self.assertIn("not found (fetch-depth 0?)", err.getvalue())

    def test_docstring_points_to_the_plugin_wide_table(self):
        assert new_deps_mod.__doc__ is not None  # narrows str | None for ty
        self.assertIn(
            'Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md',
            new_deps_mod.__doc__,
        )


if __name__ == "__main__":
    unittest.main()
