"""Offline tests for the plugin commit maintenance-assets.py locks (#150).

`copy` and `update` find the commit themselves where the plugin can tell it: in a
marketplace cache directory named after it, or in a Git checkout that tracks the plugin
(Plugin.at(), tested on temporary directories). Anywhere else, such as a synced plugin
without `.git`, `--plugin-sha` is required.

Run: python3 -m unittest tests/test_assets_plugin_sha.py
"""

from __future__ import annotations

import ast
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.asset_support import (
    NEWER_SHA,
    PLUGIN,
    ROOT,
    SCANNER,
    SHA,
    TempRepo,
    asset_list,
    run_script,
)

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
SYNCED = "plugins/synced/0a1b2c3d-sync/repo-maintenance"
BASENAME_IDIOM = re.compile(r"basename[^\n]*CLAUDE_PLUGIN_ROOT")


class PluginCommit(TempRepo):
    def setUp(self):
        super().setUp()
        places = tempfile.TemporaryDirectory()
        self.addCleanup(places.cleanup)
        self.places = Path(places.name)

    def plugin_at(self, relative: str) -> Path:
        """A copy of the plugin at places/relative; returns its maintenance-assets.py."""
        root = self.places / relative
        shutil.copytree(PLUGIN, root, ignore=shutil.ignore_patterns("__pycache__"))
        return root / "assets/maintenance-assets.py"

    def git_repo(self, relative: str) -> Path:
        """A Git repo at places/relative with one commit, so it has a HEAD."""
        repo = self.places / relative
        repo.mkdir(parents=True)
        (repo / "README.md").write_text("other repo\n", encoding="utf-8")
        subprocess.run([*GIT, "init", "-q", str(repo)], check=True)
        subprocess.run([*GIT, "-C", str(repo), "add", "README.md"], check=True)
        subprocess.run([*GIT, "-C", str(repo), "commit", "-qm", "base"], check=True)
        return repo

    def commit_all(self, repo: Path) -> str:
        subprocess.run([*GIT, "-C", str(repo), "add", "-A"], check=True)
        subprocess.run([*GIT, "-C", str(repo), "commit", "-qm", "plugin"], check=True)
        head = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        return head.stdout.strip()

    def locked_commits(self) -> set[str]:
        return {row[2] for row in self.lock_rows().values()}

    def assert_flag_required(self, script: Path) -> None:
        for args in (("copy", "--ci", "none"), ("update", SCANNER)):
            with self.subTest(verb=args[0]):
                proc = run_script(self.repo, *args, script=script)
                self.assertEqual(proc.returncode, 2, proc.stderr)
                for named in (
                    "--plugin-sha",
                    "synced plugin",
                    ".git",
                    "rev-parse HEAD",
                ):
                    self.assertIn(named, proc.stderr)
                self.assert_only_the_script_speaks(proc.stderr)
                self.assertEqual(self.files(), set(), "the target repo gains no file")

    def assert_only_the_script_speaks(self, stderr: str) -> None:
        # Git's own complaint (`fatal: not a git repository`, or `fatal: path ... exists
        # on disk, but not in 'HEAD'`) stays captured: stderr is argparse's usage line
        # and the script's message, nothing else (#301).
        self.assertNotIn("fatal:", stderr)
        usage, _, message = stderr.partition("\n")
        self.assertTrue(usage.startswith("usage: maintenance-assets.py"), stderr)
        self.assertTrue(
            message.startswith(
                "maintenance-assets.py: error: --plugin-sha is required here"
            ),
            stderr,
        )
        self.assertTrue(message.endswith('rev-parse HEAD)"\n'), stderr)

    def test_an_explicit_flag_wins_over_the_checkout_head(self):
        checkout = self.git_repo("checkout")
        script = self.plugin_at("checkout/plugins/repo-maintenance")
        self.commit_all(checkout)
        proc = run_script(
            self.repo, "copy", "--ci", "none", "--plugin-sha", SHA, script=script
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.locked_commits(), {SHA})

    def test_a_synced_plugin_without_git_requires_the_flag(self):
        self.assert_flag_required(self.plugin_at(SYNCED))

    def test_a_synced_plugin_takes_the_flag_as_given(self):
        script = self.plugin_at(SYNCED)
        proc = run_script(
            self.repo, "copy", "--ci", "none", "--plugin-sha", NEWER_SHA, script=script
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.locked_commits(), {NEWER_SHA})


class PluginAt(unittest.TestCase):
    """Plugin.at() finds the commit of a plugin root without running the script."""

    def setUp(self):
        places = tempfile.TemporaryDirectory()
        self.addCleanup(places.cleanup)
        self.places = Path(places.name)

    def plugin_files(self, relative: str) -> Path:
        """A plugin root at places/relative with only its manifest."""
        root = self.places / relative
        (root / ".claude-plugin").mkdir(parents=True)
        (root / ".claude-plugin/plugin.json").write_text("{}\n", encoding="utf-8")
        return root

    def git_repo(self, relative: str) -> Path:
        """A Git repo at places/relative with one commit, so it has a HEAD."""
        repo = self.places / relative
        repo.mkdir(parents=True, exist_ok=True)
        (repo / "README.md").write_text("other repo\n", encoding="utf-8")
        subprocess.run([*GIT, "init", "-q", str(repo)], check=True)
        subprocess.run([*GIT, "-C", str(repo), "add", "-A"], check=True)
        subprocess.run([*GIT, "-C", str(repo), "commit", "-qm", "base"], check=True)
        return repo

    def head(self, repo: Path) -> str:
        proc = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        return proc.stdout.strip()

    def test_a_cache_directory_named_after_the_commit_is_that_commit(self):
        root = self.plugin_files(f"cache/repo-maintenance/repo-maintenance/{SHA}")
        self.assertEqual(asset_list.Plugin.at(root), asset_list.Plugin(root, SHA))

    def test_a_git_checkout_is_its_head(self):
        root = self.plugin_files("checkout/plugins/repo-maintenance")
        checkout = self.git_repo("checkout")
        self.assertEqual(
            asset_list.Plugin.at(root), asset_list.Plugin(root, self.head(checkout))
        )

    def test_an_untracked_copy_inside_another_git_repo_has_no_commit(self):
        # A home directory under Git (dotfiles) must not lend its HEAD to the plugin.
        self.git_repo("home")
        root = self.plugin_files(f"home/.claude/{SYNCED}")
        self.assertEqual(asset_list.Plugin.at(root), asset_list.Plugin(root, None))

    def test_a_synced_plugin_without_git_has_no_commit(self):
        root = self.plugin_files(SYNCED)
        self.assertEqual(asset_list.Plugin.at(root), asset_list.Plugin(root, None))

    def test_the_installed_plugin_is_the_one_the_package_belongs_to(self):
        self.assertEqual(asset_list.Plugin.installed(), asset_list.Plugin.at(PLUGIN))


class PluginRoot(unittest.TestCase):
    def test_only_plugin_installed_derives_the_root_from_a_file_location(self):
        # No module fixes the plugin root at import: the scripts and the package take a
        # Plugin, and only Plugin.installed() reads the package location (#342).
        sources = [
            PLUGIN / "assets/maintenance-assets.py",
            PLUGIN / "assets/maintenance-runs.py",
            *sorted((PLUGIN / "assets/maintenance_assets").glob("*.py")),
        ]
        uses = []
        for path in sources:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            parents = {
                child: node
                for node in ast.walk(tree)
                for child in ast.iter_child_nodes(node)
            }
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id == "__file__":
                    scope = node
                    while scope in parents and not isinstance(
                        scope, (ast.FunctionDef, ast.ClassDef)
                    ):
                        scope = parents[scope]
                    name = getattr(scope, "name", "<module>")
                    uses.append((path.name, name))
        self.assertEqual(uses, [("asset_list.py", "installed")])
        self.assertFalse(hasattr(asset_list, "PLUGIN_ROOT"))


class Docs(unittest.TestCase):
    def test_no_plugin_file_derives_the_commit_from_the_plugin_root_basename(self):
        # The basename is the commit only in a marketplace cache directory; a checkout
        # or a synced plugin is named repo-maintenance (#150).
        offenders = [
            path.relative_to(PLUGIN).as_posix()
            for path in sorted(PLUGIN.rglob("*"))
            if path.is_file()
            and path.suffix in {".md", ".py", ".sh", ".yml"}
            and BASENAME_IDIOM.search(path.read_text(encoding="utf-8"))
        ]
        self.assertEqual(offenders, [])

    def test_help_says_when_the_flag_is_required(self):
        proc = run_script(ROOT, "--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--plugin-sha", proc.stdout)
        self.assertIn("synced plugin", proc.stdout)

    def test_jobs_reference_installs_absent_assets_with_copy(self):
        jobs = (PLUGIN / "skills/maintenance-run/references/jobs.md").read_text("utf-8")
        absent = next(
            line for line in jobs.split("\n- ") if line.startswith("`absent`")
        )
        self.assertIn("`copy --ci", absent)
        self.assertIn("`update` refuses", absent)


if __name__ == "__main__":
    unittest.main()
