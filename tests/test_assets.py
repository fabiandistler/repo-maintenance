"""Offline tests for plugins/repo-maintenance/assets/maintenance-assets.py.

The CLI runs against the real plugin assets in throwaway Git repos.

Run: python3 -m unittest tests/test_assets.py
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/repo-maintenance"
SCRIPT = PLUGIN / "assets/maintenance-assets.py"
SKILL = PLUGIN / "skills/maintenance-run/SKILL.md"
spec = importlib.util.spec_from_file_location("maintenance_assets", SCRIPT)
assets_mod = importlib.util.module_from_spec(spec)
sys.modules["maintenance_assets"] = assets_mod  # dataclasses resolve the module by name
spec.loader.exec_module(assets_mod)

# Files under assets/ that are not copied into target repos, with the reason.
NOT_COPIED = {"assets/maintenance-assets.py": "runs from the plugin"}


def run_script(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True, check=False
    )


class TempRepo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)

    def touch(self, *names: str) -> None:
        for name in names:
            (self.repo / name).write_text("", encoding="utf-8")

    def files(self) -> set[str]:
        return {
            p.relative_to(self.repo).as_posix()
            for p in self.repo.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(self.repo).parts
        }


class AssetList(unittest.TestCase):
    def test_every_file_under_assets_is_listed_or_excluded(self):
        listed = {a.source for a in (assets_mod.CATALOG, *assets_mod.ASSETS)}
        shipped = {
            p.relative_to(PLUGIN).as_posix()
            for p in (PLUGIN / "assets").rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        }
        self.assertEqual(shipped - listed - set(NOT_COPIED), set())
        self.assertEqual(listed - shipped, set())

    def test_targets_are_unique(self):
        targets = [a.target for a in (assets_mod.CATALOG, *assets_mod.ASSETS)]
        self.assertEqual(len(targets), len(set(targets)))

    def test_skill_names_no_asset_but_the_script(self):
        # The asset list lives only in maintenance-assets.py.
        named = set(re.findall(r"assets/[\w./-]+\.(?:sh|py|yml|md)", SKILL.read_text("utf-8")))
        self.assertEqual(named, {"assets/maintenance-assets.py"})


class Copy(TempRepo):
    def test_github_python_repo(self):
        self.touch("pyproject.toml")
        proc = run_script(self.repo, "copy", "--ci", "github")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            self.files(),
            {
                "pyproject.toml",
                "MAINTENANCE.md",
                "scripts/maintenance-scan.sh",
                "scripts/maintenance-new-deps.py",
                "scripts/maintenance-python-eol.py",
                ".github/workflows/maintenance-gate.yml",
                ".github/workflows/maintenance-new-deps.yml",
                ".github/workflows/maintenance-python-eol.yml",
            },
        )
        scanner = self.repo / "scripts/maintenance-scan.sh"
        self.assertEqual(scanner.read_bytes(), (PLUGIN / "assets/maintenance-scan.sh").read_bytes())
        self.assertEqual(scanner.stat().st_mode & 0o777, 0o755)
        self.assertIn("copied  .github/workflows/maintenance-gate.yml", proc.stdout)

    def test_uv_project_gets_the_deps_audit_workflow(self):
        self.touch("pyproject.toml", "uv.lock")
        run_script(self.repo, "copy", "--ci", "github")
        self.assertIn(".github/workflows/maintenance-deps-audit.yml", self.files())

    def test_r_package_without_ci(self):
        self.touch("DESCRIPTION")
        proc = run_script(self.repo, "copy", "--ci", "none")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            self.files(),
            {
                "DESCRIPTION",
                "MAINTENANCE.md",
                "scripts/maintenance-scan.sh",
                "scripts/maintenance-new-deps.py",
                "scripts/maintenance-r-advisories.py",
            },
        )

    def test_azure_gate_goes_to_the_repo_root(self):
        run_script(self.repo, "copy", "--ci", "azure")
        self.assertEqual(
            self.files(), {"MAINTENANCE.md", "scripts/maintenance-scan.sh", "azure-maintenance-gate.yml"}
        )

    def test_an_existing_gate_is_kept(self):
        gate = self.repo / ".github/workflows/maintenance-gate.yml"
        gate.parent.mkdir(parents=True)
        gate.write_text("name: own gate\n", encoding="utf-8")
        proc = run_script(self.repo, "copy", "--ci", "github")
        self.assertEqual(gate.read_text(encoding="utf-8"), "name: own gate\n")
        self.assertIn("kept    .github/workflows/maintenance-gate.yml (exists", proc.stdout)

    def test_a_symlinked_target_file_is_skipped(self):
        (self.repo / "scripts").mkdir()
        (self.repo / "own-scan.sh").write_text("echo own\n", encoding="utf-8")
        link = self.repo / "scripts/maintenance-scan.sh"
        link.symlink_to("../own-scan.sh")
        proc = run_script(self.repo, "copy", "--ci", "none")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(link.is_symlink())
        self.assertEqual((self.repo / "own-scan.sh").read_text(encoding="utf-8"), "echo own\n")
        self.assertIn("kept    scripts/maintenance-scan.sh (symlink", proc.stdout)

    def test_a_symlinked_parent_outside_the_repo_is_refused(self):
        # Shallow (scripts/) and nested (.github/ above .github/workflows/) ancestors.
        for linked, target in (
            ("scripts", "scripts/maintenance-scan.sh"),
            (".github", ".github/workflows/maintenance-gate.yml"),
        ):
            with self.subTest(linked=linked), tempfile.TemporaryDirectory() as outside:
                repo = Path(outside) / "repo"
                elsewhere = Path(outside) / "elsewhere"
                elsewhere.mkdir()
                subprocess.run(["git", "init", "-q", str(repo)], check=True)
                (repo / linked).symlink_to(elsewhere)
                proc = run_script(repo, "copy", "--ci", "github")
                self.assertEqual(proc.returncode, 4)
                self.assertIn(f"{target}: parent directory {linked} is a symlink", proc.stderr)
                self.assertEqual(list(elsewhere.iterdir()), [])
                self.assertFalse((repo / "MAINTENANCE.md").exists(), "nothing is written")

    def test_dry_run_writes_nothing(self):
        proc = run_script(self.repo, "copy", "--ci", "github", "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.files(), set())
        self.assertIn("would copy MAINTENANCE.md", proc.stdout)

    def test_missing_ci_is_a_usage_error(self):
        proc = run_script(self.repo, "copy")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--ci", proc.stderr)

    def test_outside_a_git_repo_exits_3(self):
        with tempfile.TemporaryDirectory() as bare:
            proc = run_script(Path(bare), "copy", "--ci", "none")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("Not inside a Git repository", proc.stderr)


class Help(unittest.TestCase):
    def test_help_is_short_and_names_the_exit_codes(self):
        proc = run_script(ROOT, "--help")
        self.assertEqual(proc.returncode, 0)
        self.assertLess(len(proc.stdout.splitlines()), 25)
        self.assertIn("Exit codes:", proc.stdout)


if __name__ == "__main__":
    unittest.main()
