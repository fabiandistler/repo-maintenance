"""Offline tests for maintenance-assets.py: the asset list, the bootstrap `copy`, and --help.

Run: python3 -m unittest tests/test_assets_copy.py
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.asset_support import (
    BOOTSTRAP,
    GATE,
    LOCK_HEADER,
    NOT_COPIED,
    PLUGIN,
    ROOT,
    SCANNER,
    SCANNER_SIBLINGS,
    SHA,
    SKILL,
    TempRepo,
    asset_list,
    cli_docstring,
    run_script,
    sha256,
)


class AssetList(unittest.TestCase):
    def test_every_file_under_assets_is_listed_or_excluded(self):
        listed = {a.source for a in (asset_list.CATALOG, *asset_list.ASSETS)}
        shipped = {
            p.relative_to(PLUGIN).as_posix()
            for p in (PLUGIN / "assets").rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        }
        not_copied = {
            path
            for path in shipped
            if any(
                path == key or (key.endswith("/") and path.startswith(key))
                for key in NOT_COPIED
            )
        }
        self.assertEqual(shipped - listed - not_copied, set())
        # A source may live outside assets/, such as the prek-hooks token script (#211).
        missing = {source for source in listed if not (PLUGIN / source).is_file()}
        self.assertEqual(missing, set())

    def test_targets_are_unique(self):
        targets = [a.target for a in (asset_list.CATALOG, *asset_list.ASSETS)]
        self.assertEqual(len(targets), len(set(targets)))

    def test_skill_names_no_asset_but_the_scripts(self):
        # The asset list lives only in maintenance-assets.py; the skill and its bootstrap
        # reference name only the scripts that run from the plugin, never a copied asset.
        named = set(
            re.findall(
                r"assets/[\w./-]+\.(?:sh|py|yml|md)",
                SKILL.read_text("utf-8") + BOOTSTRAP.read_text("utf-8"),
            )
        )
        self.assertEqual(
            named, {"assets/maintenance-assets.py", "assets/maintenance-runs.py"}
        )


# The full target set `copy` writes, by CI system and by Python markers at the repo root
# (#290). Written out, not derived from the asset list, so a changed `applies` shows here.
BASE = {"MAINTENANCE.md", "maintenance/assets.lock", SCANNER, *SCANNER_SIBLINGS}
PYTHON_BACKEND = {
    "scripts/maintenance-mutation-python",
    "scripts/maintenance_mutation_suite.py",
    "scripts/maintenance_mutation_hook.py",
}
NEW_DEPS = {
    "scripts/maintenance-new-deps.py",
    ".github/workflows/maintenance-new-deps.yml",
}
PYTHON_EOL = {
    "scripts/maintenance-python-eol.py",
    ".github/workflows/maintenance-python-eol.yml",
}
DEPS_AUDIT = {".github/workflows/maintenance-deps-audit.yml"}
LICENSES = {".github/workflows/maintenance-licenses.yml"}
UNICODE = {"scripts/maintenance-instruction-unicode.py"}
CI_ONLY = {
    "github": UNICODE | {GATE},
    "azure": UNICODE | {"azure-maintenance-gate.yml"},
    "none": set(),
}
# markers -> (copied under every CI system, copied only under --ci github)
BY_MARKERS = {
    (): (set(), set()),
    ("pyproject.toml",): (PYTHON_BACKEND, NEW_DEPS | PYTHON_EOL),
    ("pyproject.toml", ".python-version"): (PYTHON_BACKEND, NEW_DEPS | PYTHON_EOL),
    ("uv.lock",): (set(), DEPS_AUDIT | LICENSES),
}


class CopySelection(unittest.TestCase):
    def test_copied_set_by_ci_system_and_python_markers(self):
        self.assertEqual(set(CI_ONLY), set(asset_list.CI_SYSTEMS))
        for ci in asset_list.CI_SYSTEMS:
            for markers, (anywhere, github_only) in BY_MARKERS.items():
                with self.subTest(ci=ci, markers=markers):
                    with tempfile.TemporaryDirectory() as tmp:
                        repo = Path(tmp)
                        subprocess.run(["git", "init", "-q", str(repo)], check=True)
                        for marker in markers:
                            (repo / marker).write_text("", encoding="utf-8")
                        proc = run_script(repo, "copy", "--ci", ci, "--plugin-sha", SHA)
                        self.assertEqual(proc.returncode, 0, proc.stderr)
                        copied = {
                            p.relative_to(repo).as_posix()
                            for p in repo.rglob("*")
                            if p.is_file() and ".git" not in p.relative_to(repo).parts
                        }
                    expected = BASE | CI_ONLY[ci] | anywhere | set(markers)
                    if ci == "github":
                        expected |= github_only
                    self.assertEqual(copied, expected)


class Copy(TempRepo):
    def test_github_python_repo(self):
        self.touch("pyproject.toml")
        out = self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA)
        copied = {
            SCANNER,
            *SCANNER_SIBLINGS,
            "scripts/maintenance-new-deps.py",
            "scripts/maintenance-mutation-python",
            "scripts/maintenance_mutation_suite.py",
            "scripts/maintenance_mutation_hook.py",
            "scripts/maintenance-python-eol.py",
            "scripts/maintenance-instruction-unicode.py",
            GATE,
            ".github/workflows/maintenance-new-deps.yml",
            ".github/workflows/maintenance-python-eol.yml",
        }
        self.assertEqual(
            self.files(),
            {"pyproject.toml", "MAINTENANCE.md", "maintenance/assets.lock", *copied},
        )
        scanner = self.repo / SCANNER
        self.assertEqual(
            scanner.read_bytes(), (PLUGIN / "assets/maintenance-scan.sh").read_bytes()
        )
        self.assertEqual(scanner.stat().st_mode & 0o777, 0o755)
        # Only scripts get the execute bit; a workflow or MAINTENANCE.md never does (#288).
        for name in (GATE, "MAINTENANCE.md"):
            with self.subTest(asset=name):
                self.assertEqual((self.repo / name).stat().st_mode & 0o111, 0)
        self.assertIn(f"copied  {GATE}", out)
        # One lock row per copied asset, the catalog excluded, sorted by path.
        lock = (
            (self.repo / "maintenance/assets.lock")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        self.assertEqual(lock[0] + "\n", LOCK_HEADER)
        self.assertEqual([row.split("\t")[0] for row in lock[1:]], sorted(copied))
        self.assertEqual(
            self.lock_rows()[SCANNER],
            [SCANNER, "assets/maintenance-scan.sh", SHA, sha256(scanner.read_bytes())],
        )

    def test_bats_tests_get_the_bash_mutation_backend(self):
        (self.repo / "test").mkdir()
        self.touch("test/foo.bats")
        self.run_ok("copy", "--ci", "none", "--plugin-sha", SHA)
        backend = self.repo / "scripts/maintenance-mutation-bash"
        self.assertEqual(
            backend.read_bytes(),
            (PLUGIN / "assets/maintenance-mutation-bash").read_bytes(),
        )
        self.assertEqual(backend.stat().st_mode & 0o777, 0o755)

    def test_uv_project_gets_the_deps_audit_workflow(self):
        self.touch("pyproject.toml", "uv.lock")
        self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA)
        self.assertIn(".github/workflows/maintenance-deps-audit.yml", self.files())

    def test_uv_project_gets_the_licenses_gate_with_its_lock_row(self):
        self.touch("pyproject.toml", "uv.lock")
        self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA)
        target = ".github/workflows/maintenance-licenses.yml"
        self.assertIn(target, self.files())
        self.assertEqual(
            self.lock_rows()[target][:3], [target, "assets/ci/github-licenses.yml", SHA]
        )

    def test_a_project_without_uv_lock_gets_no_licenses_gate(self):
        # The gate runs `uv sync --locked`; requirements-only projects have no uv.lock.
        self.touch("pyproject.toml", "requirements.txt")
        self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA)
        self.assertNotIn(".github/workflows/maintenance-licenses.yml", self.files())

    def test_r_package_without_ci(self):
        self.touch("DESCRIPTION")
        self.run_ok("copy", "--ci", "none", "--plugin-sha", SHA)
        self.assertEqual(
            self.files(),
            {
                "DESCRIPTION",
                "MAINTENANCE.md",
                "maintenance/assets.lock",
                SCANNER,
                *SCANNER_SIBLINGS,
                "scripts/maintenance-mutation-r",
                "scripts/maintenance-mutation-r.R",
                "scripts/maintenance-new-deps.py",
                "scripts/maintenance-r-advisories.py",
            },
        )

    def test_azure_gate_goes_to_the_repo_root(self):
        self.run_ok("copy", "--ci", "azure", "--plugin-sha", SHA)
        self.assertIn("azure-maintenance-gate.yml", self.files())

    def test_azure_gate_gets_the_instruction_unicode_script_it_runs(self):
        self.run_ok("copy", "--ci", "azure", "--plugin-sha", SHA)
        self.assertIn("scripts/maintenance-instruction-unicode.py", self.files())

    def test_an_existing_gate_is_kept_and_not_locked(self):
        gate = self.repo / GATE
        gate.parent.mkdir(parents=True)
        gate.write_text("name: own gate\n", encoding="utf-8")
        out = self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA)
        self.assertEqual(gate.read_text(encoding="utf-8"), "name: own gate\n")
        self.assertIn(f"kept    {GATE} (exists", out)
        self.assertNotIn(GATE, self.lock_rows())

    def test_a_symlinked_target_file_is_skipped(self):
        (self.repo / "scripts").mkdir()
        (self.repo / "own-scan.sh").write_text("echo own\n", encoding="utf-8")
        link = self.repo / SCANNER
        link.symlink_to("../own-scan.sh")
        out = self.run_ok("copy", "--ci", "none", "--plugin-sha", SHA)
        self.assertTrue(link.is_symlink())
        self.assertEqual(
            (self.repo / "own-scan.sh").read_text(encoding="utf-8"), "echo own\n"
        )
        self.assertIn(f"kept    {SCANNER} (symlink", out)
        self.assertNotIn(SCANNER, self.lock_rows())

    def test_a_symlinked_parent_outside_the_repo_is_refused(self):
        # Shallow (scripts/) and nested (.github/ above .github/workflows/) ancestors, and
        # the directory of the lock.
        for linked, target in (
            ("scripts", SCANNER),
            (".github", GATE),
            ("maintenance", "maintenance/assets.lock"),
        ):
            with self.subTest(linked=linked), tempfile.TemporaryDirectory() as outside:
                repo = Path(outside) / "repo"
                elsewhere = Path(outside) / "elsewhere"
                elsewhere.mkdir()
                subprocess.run(["git", "init", "-q", str(repo)], check=True)
                (repo / linked).symlink_to(elsewhere)
                proc = run_script(repo, "copy", "--ci", "github", "--plugin-sha", SHA)
                self.assertEqual(proc.returncode, 4)
                self.assertIn(
                    f"{target}: parent directory {linked} is a symlink", proc.stderr
                )
                self.assertEqual(list(elsewhere.iterdir()), [])
                self.assertFalse(
                    (repo / "MAINTENANCE.md").exists(), "nothing is written"
                )

    def test_dry_run_writes_nothing(self):
        out = self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA, "--dry-run")
        self.assertEqual(self.files(), set())
        self.assertIn("would copy MAINTENANCE.md", out)

    def test_usage_errors_exit_2(self):
        # A missing --plugin-sha is a usage error only where the plugin cannot tell its
        # commit: tests/test_assets_plugin_sha.py.
        for args, missing in (
            (("copy", "--plugin-sha", SHA), "--ci"),
            (("check",), "--ci"),
            ((), "VERB"),
        ):
            with self.subTest(args=args):
                proc = run_script(self.repo, *args)
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertIn(
                    f"the following arguments are required: {missing}", proc.stderr
                )
        self.assertEqual(self.files(), set())

    def test_a_plugin_sha_that_is_no_commit_is_a_usage_error(self):
        # A --plugin-dir checkout has no commit as its directory name.
        proc = run_script(
            self.repo, "copy", "--ci", "none", "--plugin-sha", "repo-maintenance"
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--plugin-sha: expected the plugin's commit", proc.stderr)
        self.assertNotIn("repo-maintenance", proc.stderr.split("--plugin-sha:")[1])
        self.assertEqual(self.files(), set())

    def test_outside_a_git_repo_exits_3(self):
        with tempfile.TemporaryDirectory() as bare:
            proc = run_script(Path(bare), "copy", "--ci", "none", "--plugin-sha", SHA)
        self.assertEqual(proc.returncode, 3)
        self.assertIn("Not inside a Git repository", proc.stderr)

    def assert_python_backend_copied(self):
        self.run_ok("copy", "--ci", "none", "--plugin-sha", SHA)
        for name in (
            "maintenance-mutation-python",
            "maintenance_mutation_suite.py",
            "maintenance_mutation_hook.py",
        ):
            with self.subTest(asset=name):
                copied = self.repo / "scripts" / name
                self.assertEqual(
                    copied.read_bytes(), (PLUGIN / "assets" / name).read_bytes()
                )
                self.assertEqual(copied.stat().st_mode & 0o777, 0o755)

    def test_pyproject_gets_the_python_mutation_backend(self):
        self.touch("pyproject.toml")
        self.assert_python_backend_copied()

    def test_requirements_file_gets_the_python_mutation_backend(self):
        self.touch("requirements.txt")
        self.assert_python_backend_copied()

    def test_r_package_gets_no_python_backend(self):
        self.touch("DESCRIPTION")
        self.run_ok("copy", "--ci", "none", "--plugin-sha", SHA)
        self.assertNotIn("scripts/maintenance-mutation-python", self.files())
        self.assertNotIn("scripts/maintenance_mutation_suite.py", self.files())
        self.assertNotIn("scripts/maintenance_mutation_hook.py", self.files())


class Help(unittest.TestCase):
    def test_help_is_short_and_names_the_exit_codes(self):
        proc = run_script(ROOT, "--help")
        self.assertEqual(proc.returncode, 0)
        self.assertLess(len(proc.stdout.splitlines()), 25)
        self.assertIn("Exit codes:", proc.stdout)

    def test_help_describes_the_script_with_its_docstring_summary(self):
        _, _, summary = cli_docstring().splitlines()[0].partition(" - ")
        proc = run_script(ROOT, "--help")
        self.assertIn(f"\n\n{summary}\n\n", proc.stdout)

    def test_each_verb_shares_its_line_with_its_help(self):
        # Python 3.11's argparse put `append-jobs` on a line of its own (#178).
        proc = run_script(ROOT, "--help")
        for verb in ("copy", "check", "update", "append-jobs"):
            self.assertRegex(proc.stdout, rf"(?m)^    {verb} +\S")

    def test_help_is_the_same_on_python_3_11(self):
        # 3.11 is the oldest Python scripts/maintenance-baseline.sh supports.
        try:
            found = subprocess.run(
                ["uv", "python", "find", "--no-project", "3.11"],
                capture_output=True,
                text=True,
                check=False,
            )
        except FileNotFoundError:
            self.skipTest("uv not on PATH")
        if found.returncode != 0:
            self.skipTest("no Python 3.11 installed")
        python311 = found.stdout.strip()
        old = run_script(ROOT, "--help", python=python311)
        self.assertEqual(old.returncode, 0, old.stderr)
        self.assertEqual(old.stdout, run_script(ROOT, "--help").stdout)

    def test_docstring_points_to_the_plugin_wide_exit_code_table(self):
        self.assertIn(
            'Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md',
            cli_docstring(),
        )


if __name__ == "__main__":
    unittest.main()
