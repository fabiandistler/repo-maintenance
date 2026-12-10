"""Offline tests for the asset lock module's boundary (#346): maintenance-assets.py only
parses arguments and imports the module's interface, and the module checks every path
it writes, the lock file included.

Run: python3 -m unittest tests/test_assets_lock_module.py
"""

from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

from tests.asset_support import (
    GATE,
    NEWER_SHA,
    PLUGIN,
    SCANNER,
    SCRIPT,
    SHA,
    TempRepo,
    asset_list,
    lock,
    run_script,
)

LOCK_MODULE = PLUGIN / "assets/maintenance_assets/lock.py"
# What the script may import from its package: the asset lock module (used only through
# its interface), the catalog's append-jobs, the error types, Repo, Plugin and repo_root.
ALLOWED_IMPORTS = {
    ("maintenance_assets", "lock"),
    ("maintenance_assets.catalog", "append_jobs"),
    ("maintenance_assets.errors", "Refused"),
    ("maintenance_assets.errors", "RepoProblem"),
    ("maintenance_assets.asset_list", "Plugin"),
    ("maintenance_assets.asset_list", "Repo"),
    ("maintenance_assets.repo", "repo_root"),
}
INTERFACE = {"copy", "check", "update", "fingerprint"}


def script_tree() -> ast.Module:
    return ast.parse(SCRIPT.read_text(encoding="utf-8"))


class ScriptBoundary(unittest.TestCase):
    def test_the_script_imports_only_the_interface(self):
        tree = script_tree()
        imported = {
            (node.module, alias.name)
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and (node.module or "").startswith("maintenance_assets")
            for alias in node.names
        }
        self.assertLessEqual(imported, ALLOWED_IMPORTS)
        plain = [
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
            if alias.name.startswith("maintenance_assets")
        ]
        self.assertEqual([], plain)
        used = {
            node.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "lock"
        }
        self.assertLessEqual(used, INTERFACE)

    def test_the_script_holds_no_asset_lock_logic(self):
        tree = script_tree()
        defined = {
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.ClassDef))
        }
        self.assertEqual({"plugin_sha", "HelpFormatter", "parser", "main"}, defined)
        names = {
            target.id
            for node in tree.body
            if isinstance(node, ast.Assign)
            for target in node.targets
            if isinstance(target, ast.Name)
        }
        self.assertEqual({"HELP_EPILOG", "NO_PLUGIN_SHA"}, names)

    def test_every_write_in_the_module_goes_through_the_checked_write(self):
        tree = ast.parse(LOCK_MODULE.read_text(encoding="utf-8"))
        writers = []
        for function in tree.body:
            if not isinstance(function, ast.FunctionDef):
                continue
            for node in ast.walk(function):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id in ("create_file", "overwrite_file")
                ):
                    writers.append(function.name)
        self.assertEqual({"_write"}, set(writers))


class LockFileWrite(TempRepo):
    """The lock file is checked like every other write, by the module itself."""

    def setUp(self):
        super().setUp()
        self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA)
        self.lock_path = self.repo / "maintenance/assets.lock"
        self.outside = tempfile.TemporaryDirectory()
        self.addCleanup(self.outside.cleanup)

    def symlink_lock(self) -> Path:
        """Move the lock out of the repo and leave a symlink to it; returns the file."""
        moved = Path(self.outside.name) / "assets.lock"
        self.lock_path.rename(moved)
        self.lock_path.symlink_to(moved)
        return moved

    def test_a_symlinked_lock_file_is_refused_by_the_script(self):
        rows = self.lock_rows()
        del rows[GATE]
        self.write_lock(*(tuple(row) for row in rows.values()))
        moved = self.symlink_lock()
        before = moved.read_bytes()
        # The gate is unlocked: the only file `update` writes is the lock.
        proc = run_script(self.repo, "update", "--plugin-sha", NEWER_SHA, GATE)
        self.assertEqual(4, proc.returncode, proc.stdout)
        self.assertEqual(
            "maintenance/assets.lock: is a symlink; not writing through it",
            proc.stderr.strip(),
        )
        self.assertEqual(before, moved.read_bytes())

    def test_the_module_refuses_a_symlinked_lock_file_itself(self):
        from maintenance_assets.errors import Refused

        (self.repo / SCANNER).unlink()
        moved = self.symlink_lock()
        before = moved.read_bytes()
        plugin = asset_list.Plugin(PLUGIN, NEWER_SHA)
        repo = asset_list.Repo(self.repo, "github")
        for name, call in (
            ("copy", lambda: lock.copy(plugin, repo, dry_run=False)),
            ("update", lambda: lock.update(plugin, repo, [GATE], dry_run=False)),
        ):
            with self.subTest(verb=name), self.assertRaises(Refused) as raised:
                call()
            self.assertIn(
                "maintenance/assets.lock: is a symlink; not writing through it",
                str(raised.exception),
            )
        self.assertEqual(before, moved.read_bytes())
        self.assertFalse((self.repo / SCANNER).exists(), "nothing is written")


if __name__ == "__main__":
    unittest.main()
