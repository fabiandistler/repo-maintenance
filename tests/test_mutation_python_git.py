"""The Python backend's copy is a git work tree, so tests that ask git pass there (#280)."""

import shlex
import shutil
import subprocess
import textwrap

from tests.test_mutation_python import BackendCase, mutant

# Like tests/test_docs_*.py: asks git which files the checkout tracks.
TEST_TRACKED = textwrap.dedent("""\
    import re
    import subprocess
    import unittest
    from pathlib import Path

    ROOT = Path(__file__).resolve().parents[1]


    class TrackedTest(unittest.TestCase):
        def test_the_readme_names_exactly_the_tracked_modules(self):
            out = subprocess.run(
                ["git", "-C", str(ROOT), "ls-files", "--", "*.py"],
                capture_output=True, text=True, check=True,
            ).stdout
            modules = sorted(name for name in out.split() if "/" not in name)
            readme = (ROOT / "README.md").read_text(encoding="utf-8")
            self.assertEqual(modules, sorted(re.findall(r"\\w+\\.py", readme)))
    """)


class WorkTree(BackendCase):
    def setUp(self):
        super().setUp()
        (self.repo / "tests/test_tracked.py").write_text(TEST_TRACKED, encoding="utf-8")

    def test_a_test_that_asks_git_for_the_tracked_files_passes_in_the_copy(self):
        (self.repo / "README.md").write_text("calc.py adds.\n", encoding="utf-8")
        self.mutants["calc.py"] = [mutant("assertion", "core/A")]
        self.assertIn("count assertion 1", self.records(300, "calc.py"))

    def test_a_tracked_file_that_gitignore_matches_is_indexed_in_the_copy(self):
        (self.repo / ".gitignore").write_text("generated.py\n", encoding="utf-8")
        (self.repo / "generated.py").write_text("X = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "-f", "generated.py"], cwd=self.repo, check=True)
        (self.repo / "README.md").write_text(
            "calc.py, generated.py\n", encoding="utf-8"
        )
        self.mutants["calc.py"] = [mutant("assertion", "core/A")]
        self.assertIn("count assertion 1", self.records(300, "calc.py"))

    def test_a_test_that_asks_git_still_fails_on_a_real_problem(self):
        (self.repo / "README.md").write_text("Nothing named.\n", encoding="utf-8")
        done = self.run_backend(300, "calc.py")
        self.assertEqual(
            (done.returncode, done.stdout),
            (10, "baseline suite red in a clean copy of the tree\n"),
        )
        self.assertIn("AssertionError", done.stderr)  # a failed check, not a git error

    def test_a_copy_git_cannot_index_is_skipped(self):
        real_git = shutil.which("git")
        if real_git is None:
            self.skipTest(
                "git not on PATH: the stub git hands ls-files to the real one"
            )
        git = self.bin / "git"
        git.write_text(
            f'#!/bin/sh\n[ "$3" = ls-files ] && exec {shlex.quote(real_git)} "$@"\nexit 128\n'
        )
        git.chmod(0o755)
        done = self.run_backend(300, "calc.py")
        self.assertEqual(
            (done.returncode, done.stdout, done.stderr),
            (10, "git could not index the copy of the tree\n", ""),
        )
