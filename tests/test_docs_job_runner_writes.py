"""The job-runner's copy of a linked worktree writes nothing back to the original (#454).

In a linked worktree `.git` is a file that points into the main repository, so a `cp -a`
copy shares the original's index and branch. *Writes* in the job-runner prompt names the
case and the commands that make a separate copy. The test runs those commands, as the
prompt quotes them, in a real linked worktree and checks that `git add` and `git commit`
in the copy leave the original's `git status` and branch unchanged.

Run: python3 -m unittest tests/test_docs_job_runner_writes.py
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.asset_support import PLUGIN
from tests.test_docs_coverage import section

JOB_RUNNER = PLUGIN / "agents/job-runner.md"
DETECT = "`git rev-parse --git-dir` and `git rev-parse --git-common-dir` differ"
CLONE = "git clone --no-hardlinks <top> <copy>"
OVERLAY = "tar -C <top> --exclude=./.git -cf - . | tar -C <copy> -xf -"
IDENTITY = ("-c", "user.name=test", "-c", "user.email=test@example.invalid")


def flat(text: str) -> str:
    return " ".join(text.split())


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *IDENTITY, *args], cwd=cwd, capture_output=True, text=True, check=True
    ).stdout


def documented(command: str, top: Path, copy: Path) -> None:
    """Runs a command the prompt quotes, with its placeholders filled in."""
    line = command.replace("<top>", str(top)).replace("<copy>", str(copy))
    subprocess.run(["bash", "-c", line], check=True, capture_output=True)


class LinkedWorktreeCopy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.writes = flat(section(JOB_RUNNER.read_text(encoding="utf-8"), "Writes"))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        main, self.linked, self.copy = root / "main", root / "linked", root / "copy"
        main.mkdir()
        git(main, "init", "-q")
        (main / "kept.txt").write_text("committed\n", encoding="utf-8")
        git(main, "add", "kept.txt")
        git(main, "commit", "-qm", "init")
        git(main, "worktree", "add", "-q", "-b", "feature", str(self.linked))
        (self.linked / "kept.txt").write_text("changed\n", encoding="utf-8")
        (self.linked / "new.txt").write_text("untracked\n", encoding="utf-8")

    def test_writes_names_the_linked_worktree_case_and_its_commands(self):
        for text in (DETECT, f"`{CLONE}`", f"`{OVERLAY}`", "delete the `.git` file"):
            with self.subTest(text=text):
                self.assertIn(text, self.writes)

    def test_the_case_is_detected_in_a_linked_worktree(self):
        git_dir = git(self.linked, "rev-parse", "--path-format=absolute", "--git-dir")
        common = git(
            self.linked, "rev-parse", "--path-format=absolute", "--git-common-dir"
        )
        self.assertNotEqual(git_dir, common)

    def test_writes_in_the_copy_leave_the_original_unchanged(self):
        status = git(self.linked, "status", "--porcelain")
        head = git(self.linked, "rev-parse", "HEAD")
        for command in (CLONE, OVERLAY):
            documented(command, self.linked, self.copy)

        self.assertEqual(status, git(self.copy, "status", "--porcelain"))
        (self.copy / "added.txt").write_text("copy only\n", encoding="utf-8")
        git(self.copy, "add", "-A")
        git(self.copy, "commit", "-qm", "in the copy")

        self.assertEqual(status, git(self.linked, "status", "--porcelain"))
        self.assertEqual(head, git(self.linked, "rev-parse", "HEAD"))
        self.assertEqual("feature\n", git(self.linked, "branch", "--show-current"))
        self.assertFalse((self.linked / "added.txt").exists())


if __name__ == "__main__":
    unittest.main()
