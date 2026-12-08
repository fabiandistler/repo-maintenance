"""Offline tests for repo_root(), which maintenance-assets.py and maintenance-runs.py
share (#321): the top level from the repo root and from a subdirectory, and exit 3 with
the same message outside Git.

Run: python3 -m unittest tests/test_assets_repo_root.py
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.asset_support import SCRIPT, TEMPLATE, TempRepo

RUNS_SCRIPT = SCRIPT.parent / "maintenance-runs.py"
# A verb per script that reads the target repo and writes nothing.
READ_ONLY = {SCRIPT: ("check", "--ci", "none"), RUNS_SCRIPT: ("due",)}
OUTSIDE = "Not inside a Git repository: run from the target repo.\n"


def run(script: Path, cwd: Path, env: dict[str, str] | None = None):
    return subprocess.run(
        [sys.executable, str(script), *READ_ONLY[script]],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


class RepoRoot(TempRepo):
    def setUp(self):
        super().setUp()
        (self.repo / "MAINTENANCE.md").write_text(
            TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8"
        )
        self.subdir = self.repo / "docs" / "deep"
        self.subdir.mkdir(parents=True)
        self.outside = tempfile.TemporaryDirectory()
        self.addCleanup(self.outside.cleanup)
        # Stops Git from finding a repository above the temp directory.
        self.no_repo_env = dict(
            os.environ, GIT_CEILING_DIRECTORIES=str(Path(self.outside.name).parent)
        )

    def chdir(self, path: Path) -> None:
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(path)

    def test_the_top_level_from_the_root_and_a_subdirectory(self):
        from maintenance_assets.repo import repo_root

        for cwd in (self.repo, self.subdir):
            with self.subTest(cwd=cwd.name):
                self.chdir(cwd)
                self.assertEqual(self.repo.resolve(), repo_root().resolve())

    def test_outside_git_is_a_repo_problem(self):
        from maintenance_assets.errors import RepoProblem
        from maintenance_assets.repo import repo_root

        self.chdir(Path(self.outside.name))
        with (
            mock.patch.dict(os.environ, self.no_repo_env),
            self.assertRaises(RepoProblem) as raised,
        ):
            repo_root()
        self.assertEqual(OUTSIDE.rstrip("\n"), str(raised.exception))

    def test_both_scripts_import_it_instead_of_defining_it(self):
        for script in READ_ONLY:
            with self.subTest(script=script.name):
                tree = ast.parse(script.read_text(encoding="utf-8"))
                defined = {
                    node.name for node in tree.body if isinstance(node, ast.FunctionDef)
                }
                imported = {
                    (node.module, alias.name)
                    for node in tree.body
                    if isinstance(node, ast.ImportFrom)
                    for alias in node.names
                }
                self.assertNotIn("repo_root", defined)
                self.assertIn(("maintenance_assets.repo", "repo_root"), imported)

    def test_both_scripts_give_the_same_output_from_a_subdirectory(self):
        for script in READ_ONLY:
            with self.subTest(script=script.name):
                at_root = run(script, self.repo)
                below = run(script, self.subdir)
                self.assertEqual(0, at_root.returncode, at_root.stderr)
                self.assertEqual(
                    (at_root.returncode, at_root.stdout, at_root.stderr),
                    (below.returncode, below.stdout, below.stderr),
                )

    def test_both_scripts_exit_3_outside_git(self):
        for script in READ_ONLY:
            with self.subTest(script=script.name):
                proc = run(script, Path(self.outside.name), self.no_repo_env)
                self.assertEqual(
                    (3, "", OUTSIDE), (proc.returncode, proc.stdout, proc.stderr)
                )


if __name__ == "__main__":
    unittest.main()
