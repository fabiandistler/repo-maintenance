"""Offline tests for plugins/repo-maintenance/assets/maintenance-assets.py.

The CLI runs against the real plugin assets in throwaway Git repos.

Run: python3 -m unittest tests/test_assets.py
"""

from __future__ import annotations

import hashlib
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
TEMPLATE = PLUGIN / "assets/MAINTENANCE.template.md"
spec = importlib.util.spec_from_file_location("maintenance_assets", SCRIPT)
assets_mod = importlib.util.module_from_spec(spec)
sys.modules["maintenance_assets"] = assets_mod  # dataclasses resolve the module by name
spec.loader.exec_module(assets_mod)

# Files under assets/ that are not copied into target repos, with the reason.
NOT_COPIED = {"assets/maintenance-assets.py": "runs from the plugin"}
SHA = "7d63597a2ec6"
NEWER_SHA = "0123456789ab"
LOCK_HEADER = "path\tsource\tplugin_sha\tsha256\n"
SCANNER = "scripts/maintenance-scan.sh"
GATE = ".github/workflows/maintenance-gate.yml"


def run_script(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True, check=False
    )


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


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

    def run_ok(self, *args: str) -> str:
        proc = run_script(self.repo, *args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def lock_rows(self) -> dict[str, list[str]]:
        lines = (self.repo / "maintenance/assets.lock").read_text(encoding="utf-8").splitlines()
        return {line.split("\t")[0]: line.split("\t") for line in lines[1:]}

    def write_lock(self, *rows: tuple[str, str, str, str]) -> None:
        lock = self.repo / "maintenance/assets.lock"
        lock.parent.mkdir(exist_ok=True)
        lock.write_text(LOCK_HEADER + "".join("\t".join(r) + "\n" for r in rows), encoding="utf-8")

    def states(self) -> dict[str, str]:
        """path -> state from `check --ci github`."""
        out = self.run_ok("check", "--ci", "github")
        return {
            m[2]: m[1] for m in re.finditer(r"^([\w-]+) +(\S+) <- ", out, flags=re.MULTILINE)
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
        out = self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA)
        copied = {
            SCANNER,
            "scripts/maintenance-new-deps.py",
            "scripts/maintenance-python-eol.py",
            GATE,
            ".github/workflows/maintenance-new-deps.yml",
            ".github/workflows/maintenance-python-eol.yml",
        }
        self.assertEqual(
            self.files(),
            {"pyproject.toml", "MAINTENANCE.md", "maintenance/assets.lock", *copied},
        )
        scanner = self.repo / SCANNER
        self.assertEqual(scanner.read_bytes(), (PLUGIN / "assets/maintenance-scan.sh").read_bytes())
        self.assertEqual(scanner.stat().st_mode & 0o777, 0o755)
        self.assertIn(f"copied  {GATE}", out)
        # One lock row per copied asset, the catalog excluded, sorted by path.
        lock = (self.repo / "maintenance/assets.lock").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lock[0] + "\n", LOCK_HEADER)
        self.assertEqual([row.split("\t")[0] for row in lock[1:]], sorted(copied))
        self.assertEqual(
            self.lock_rows()[SCANNER],
            [SCANNER, "assets/maintenance-scan.sh", SHA, sha256(scanner.read_bytes())],
        )

    def test_uv_project_gets_the_deps_audit_workflow(self):
        self.touch("pyproject.toml", "uv.lock")
        self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA)
        self.assertIn(".github/workflows/maintenance-deps-audit.yml", self.files())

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
                "scripts/maintenance-new-deps.py",
                "scripts/maintenance-r-advisories.py",
            },
        )

    def test_azure_gate_goes_to_the_repo_root(self):
        self.run_ok("copy", "--ci", "azure", "--plugin-sha", SHA)
        self.assertIn("azure-maintenance-gate.yml", self.files())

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
        self.assertEqual((self.repo / "own-scan.sh").read_text(encoding="utf-8"), "echo own\n")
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
                self.assertIn(f"{target}: parent directory {linked} is a symlink", proc.stderr)
                self.assertEqual(list(elsewhere.iterdir()), [])
                self.assertFalse((repo / "MAINTENANCE.md").exists(), "nothing is written")

    def test_dry_run_writes_nothing(self):
        out = self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA, "--dry-run")
        self.assertEqual(self.files(), set())
        self.assertIn("would copy MAINTENANCE.md", out)

    def test_usage_errors_exit_2(self):
        for args in (("copy", "--plugin-sha", SHA), ("copy", "--ci", "none")):
            with self.subTest(args=args):
                self.assertEqual(run_script(self.repo, *args).returncode, 2)

    def test_a_plugin_sha_that_is_no_commit_is_a_usage_error(self):
        # A --plugin-dir checkout has no commit as its directory name.
        proc = run_script(self.repo, "copy", "--ci", "none", "--plugin-sha", "repo-maintenance")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--plugin-sha: expected the plugin's commit", proc.stderr)
        self.assertNotIn("repo-maintenance", proc.stderr.split("--plugin-sha:")[1])
        self.assertEqual(self.files(), set())

    def test_outside_a_git_repo_exits_3(self):
        with tempfile.TemporaryDirectory() as bare:
            proc = run_script(Path(bare), "copy", "--ci", "none", "--plugin-sha", SHA)
        self.assertEqual(proc.returncode, 3)
        self.assertIn("Not inside a Git repository", proc.stderr)


class Check(TempRepo):
    """A GitHub Python repo bootstrapped with the lock, then changed per test."""

    def setUp(self):
        super().setUp()
        self.touch("pyproject.toml")
        self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA)
        self.scanner = self.repo / SCANNER
        self.plugin_scanner = (PLUGIN / "assets/maintenance-scan.sh").read_bytes()

    def lock_scanner_as(self, content: bytes) -> None:
        """Rewrite the scanner's lock row as if the copy had been `content`."""
        rows = self.lock_rows()
        rows[SCANNER][3] = sha256(content)
        self.write_lock(*(tuple(row) for row in rows.values()))

    def test_a_fresh_bootstrap_is_current(self):
        out = self.run_ok("check", "--ci", "github")
        self.assertEqual(set(self.states().values()), {"current"})
        self.assertIn("lock      maintenance/assets.lock: 6 rows", out)
        self.assertIn("catalog   MAINTENANCE.md states the template's jobs", out)
        self.assertIn("summary   0 for `update` or `append-jobs`, 0 to report", out)

    def test_an_unchanged_copy_of_an_older_plugin_is_outdated(self):
        self.scanner.write_bytes(b"old scanner\n")
        self.lock_scanner_as(b"old scanner\n")
        self.assertEqual(self.states()[SCANNER], "outdated")

    def test_a_copy_changed_here_is_adapted(self):
        self.scanner.write_bytes(self.plugin_scanner + b"# local\n")
        self.assertEqual(self.states()[SCANNER], "adapted")

    def test_a_stale_row_on_a_copy_equal_to_the_plugin_is_unlocked(self):
        self.lock_scanner_as(b"old scanner\n")
        self.assertEqual(self.states()[SCANNER], "unlocked")

    def test_without_a_lock(self):
        # Pre-lock repo: an identical copy gets a row via `update`, a differing one is
        # reported.
        (self.repo / "maintenance/assets.lock").unlink()
        self.scanner.write_bytes(b"own scanner\n")
        out = self.run_ok("check", "--ci", "github")
        self.assertIn("lock      maintenance/assets.lock: missing", out)
        states = self.states()
        self.assertEqual(states[SCANNER], "unknown")
        self.assertEqual(states[GATE], "unlocked")

    def test_deleted_absent_symlink_and_retired(self):
        (self.repo / GATE).unlink()
        self.touch("uv.lock")  # the deps-audit workflow now applies, never copied
        self.scanner.unlink()
        self.scanner.symlink_to("maintenance-new-deps.py")
        rows = self.lock_rows()
        rows["scripts/old.sh"] = ["scripts/old.sh", "assets/old.sh", SHA, "0" * 64]
        self.write_lock(*(tuple(row) for row in rows.values()))
        states = self.states()
        self.assertEqual(states[GATE], "deleted")
        self.assertEqual(states[".github/workflows/maintenance-deps-audit.yml"], "absent")
        self.assertEqual(states[SCANNER], "symlink")
        self.assertEqual(states["scripts/old.sh"], "retired")

    def test_a_malformed_lock_exits_3_naming_line_and_field(self):
        lock = self.repo / "maintenance/assets.lock"
        for text, message in (
            ("path\tsource\n", "line 1: expected the tab-separated header"),
            (LOCK_HEADER + "a\tb\tc\n", "line 2: expected 4 tab-separated fields"),
            (LOCK_HEADER + f"a\tb\t{SHA}\tsecret-value\n", "line 2: field sha256"),
            (LOCK_HEADER + f"a\tb\tsecret-value\t{'0' * 64}\n", "line 2: field plugin_sha"),
            (LOCK_HEADER + f"a\tb\t{SHA}\t{'0' * 64}\n" * 2, "line 3: field path repeats"),
        ):
            with self.subTest(message=message):
                lock.write_text(text, encoding="utf-8")
                proc = run_script(self.repo, "check", "--ci", "github")
                self.assertEqual(proc.returncode, 3)
                self.assertIn(message, proc.stderr)
                self.assertNotIn("secret-value", proc.stderr)

    def test_without_maintenance_md_exits_3(self):
        (self.repo / "MAINTENANCE.md").unlink()
        proc = run_script(self.repo, "check", "--ci", "github")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("MAINTENANCE.md is missing", proc.stderr)


class Update(Check):
    def test_an_outdated_copy_is_replaced_and_relocked(self):
        self.scanner.write_bytes(b"old scanner\n")
        self.scanner.chmod(0o700)
        self.lock_scanner_as(b"old scanner\n")
        out = self.run_ok("update", "--plugin-sha", NEWER_SHA, SCANNER)
        self.assertIn(f"replaced {SCANNER}", out)
        self.assertEqual(self.scanner.read_bytes(), self.plugin_scanner)
        self.assertEqual(self.scanner.stat().st_mode & 0o777, 0o700, "the file keeps its mode")
        self.assertEqual(self.lock_rows()[SCANNER][2:], [NEWER_SHA, sha256(self.plugin_scanner)])
        self.assertEqual(self.states()[SCANNER], "current")

    def test_an_unlocked_copy_only_gets_its_row(self):
        (self.repo / "maintenance/assets.lock").unlink()
        out = self.run_ok("update", "--plugin-sha", NEWER_SHA, GATE)
        self.assertIn(f"locked {GATE}", out)
        self.assertEqual(list(self.lock_rows()), [GATE])
        self.assertEqual(self.states()[GATE], "current")

    def test_refusals_exit_4_and_write_nothing(self):
        # The scanner is outdated, so only the other path in each call is refused.
        self.scanner.write_bytes(b"old scanner\n")
        self.lock_scanner_as(b"old scanner\n")
        (self.repo / GATE).write_text("name: own gate\n", encoding="utf-8")
        new_deps = self.repo / "scripts/maintenance-new-deps.py"
        new_deps.unlink()
        new_deps.symlink_to("maintenance-scan.sh")
        lock_before = (self.repo / "maintenance/assets.lock").read_bytes()
        for path, reason in (
            (GATE, "adapted; only outdated or unlocked copies are updated"),
            ("scripts/maintenance-new-deps.py", "symlink; only outdated"),
            ("README.md", "not a target in the plugin's asset list"),
        ):
            with self.subTest(path=path):
                proc = run_script(self.repo, "update", "--plugin-sha", NEWER_SHA, SCANNER, path)
                self.assertEqual(proc.returncode, 4)
                self.assertIn(f"{path}: {reason}", proc.stderr)
                self.assertEqual(self.scanner.read_bytes(), b"old scanner\n")
                self.assertEqual((self.repo / "maintenance/assets.lock").read_bytes(), lock_before)

    def test_a_symlinked_lock_directory_is_refused(self):
        self.scanner.write_bytes(b"old scanner\n")
        self.lock_scanner_as(b"old scanner\n")
        with tempfile.TemporaryDirectory() as outside:
            moved = Path(outside) / "maintenance"
            (self.repo / "maintenance").rename(moved)
            (self.repo / "maintenance").symlink_to(moved)
            lock_before = (moved / "assets.lock").read_bytes()
            proc = run_script(self.repo, "update", "--plugin-sha", NEWER_SHA, SCANNER)
            self.assertEqual(proc.returncode, 4)
            self.assertIn("maintenance/assets.lock: parent directory maintenance is a symlink", proc.stderr)
            self.assertEqual((moved / "assets.lock").read_bytes(), lock_before)
            self.assertEqual(self.scanner.read_bytes(), b"old scanner\n")

    def test_an_unknown_copy_is_refused(self):
        (self.repo / "maintenance/assets.lock").unlink()
        self.scanner.write_bytes(b"own scanner\n")
        proc = run_script(self.repo, "update", "--plugin-sha", NEWER_SHA, SCANNER)
        self.assertEqual(proc.returncode, 4)
        self.assertIn(f"{SCANNER}: unknown", proc.stderr)

    def test_dry_run_writes_nothing(self):
        self.scanner.write_bytes(b"old scanner\n")
        self.lock_scanner_as(b"old scanner\n")
        lock_before = (self.repo / "maintenance/assets.lock").read_bytes()
        out = self.run_ok("update", "--plugin-sha", NEWER_SHA, "--dry-run", SCANNER)
        self.assertIn(f"would be replaced {SCANNER}", out)
        self.assertEqual(self.scanner.read_bytes(), b"old scanner\n")
        self.assertEqual((self.repo / "maintenance/assets.lock").read_bytes(), lock_before)


class Pins(TempRepo):
    """Workflow pins belong to the target repo: Dependabot moves them, `update` keeps them."""

    CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1"
    BUMPED = "actions/checkout@" + "1" * 40 + " # v8.0.0"
    GITLEAKS = "        uses: gitleaks/gitleaks-action@e0c47f4f8be36e29cdc102c57e68cb5cbf0e8d1e # v3.0.0\n"

    def setUp(self):
        super().setUp()
        self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA)
        self.gate = self.repo / GATE
        self.plugin_gate = (PLUGIN / "assets/ci/github-maintenance-gate.yml").read_text(encoding="utf-8")
        self.assertEqual(self.plugin_gate.count(self.CHECKOUT), 4, "fixture: checkout is used 4 times")
        self.assertEqual(self.plugin_gate.count(self.GITLEAKS), 1, "fixture: gitleaks is used once")

    def copied_from_older_plugin(self, older: str, repo_version: str) -> None:
        """The gate as copied from an older plugin, then changed here to repo_version."""
        rows = self.lock_rows()
        older_print = assets_mod.fingerprint(assets_mod.BY_TARGET[GATE], older.encode("utf-8"))
        rows[GATE] = [GATE, "assets/ci/github-maintenance-gate.yml", SHA, older_print]
        self.write_lock(*(tuple(row) for row in rows.values()))
        self.gate.write_text(repo_version, encoding="utf-8")

    def test_a_pin_only_difference_is_unchanged(self):
        self.gate.write_text(self.plugin_gate.replace(self.CHECKOUT, self.BUMPED), encoding="utf-8")
        self.assertEqual(self.states()[GATE], "current")
        older = "# an older plugin version\n" + self.plugin_gate
        self.copied_from_older_plugin(older, older.replace(self.CHECKOUT, self.BUMPED))
        self.assertEqual(self.states()[GATE], "outdated")

    def test_an_update_keeps_the_repos_pins(self):
        older = "# an older plugin version\n" + self.plugin_gate
        self.copied_from_older_plugin(older, older.replace(self.CHECKOUT, self.BUMPED))
        self.run_ok("update", "--plugin-sha", NEWER_SHA, GATE)
        self.assertEqual(
            self.gate.read_text(encoding="utf-8"), self.plugin_gate.replace(self.CHECKOUT, self.BUMPED)
        )
        self.assertEqual(self.states()[GATE], "current")

    def test_an_action_new_to_the_repo_takes_the_plugins_pin(self):
        older = self.plugin_gate.replace(self.GITLEAKS, "")
        self.copied_from_older_plugin(older, older.replace(self.CHECKOUT, self.BUMPED))
        self.run_ok("update", "--plugin-sha", NEWER_SHA, GATE)
        updated = self.gate.read_text(encoding="utf-8")
        self.assertIn(self.GITLEAKS, updated)
        self.assertEqual(updated, self.plugin_gate.replace(self.CHECKOUT, self.BUMPED))

    def test_one_action_pinned_to_two_refs_is_reported_not_updated(self):
        older = "# an older plugin version\n" + self.plugin_gate
        twice = older.replace(self.CHECKOUT, self.BUMPED, 1)
        self.copied_from_older_plugin(older, twice)
        self.assertEqual(self.states()[GATE], "pinned-twice")
        proc = run_script(self.repo, "update", "--plugin-sha", NEWER_SHA, GATE)
        self.assertEqual(proc.returncode, 4)
        self.assertIn(f"{GATE}: pinned-twice; only outdated or unlocked copies are updated", proc.stderr)
        self.assertEqual(self.gate.read_text(encoding="utf-8"), twice)

    def test_only_remote_action_pins_are_normalized(self):
        gate = assets_mod.BY_TARGET[GATE]
        for local_use in ("      - uses: ./.github/actions/setup@v1\n", "      - uses: docker://alpine@v1\n"):
            with self.subTest(use=local_use):
                moved = local_use.replace("@v1", "@v2").encode("utf-8")
                self.assertNotEqual(
                    assets_mod.fingerprint(gate, local_use.encode("utf-8")), assets_mod.fingerprint(gate, moved)
                )
        scanner = assets_mod.BY_TARGET[SCANNER]
        script = b"uses: actions/checkout@v1 # v1\n"
        self.assertEqual(assets_mod.fingerprint(scanner, script), sha256(script), "scripts hash raw")


class CatalogJobs(TempRepo):
    def setUp(self):
        super().setUp()
        self.catalog = self.repo / "MAINTENANCE.md"
        self.template = TEMPLATE.read_text(encoding="utf-8")

    def write_catalog(self, text: str) -> None:
        self.catalog.write_text(text, encoding="utf-8")

    def without_asset_drift(self) -> str:
        """The template as it was before job 8 existed."""
        lines = self.template.splitlines(keepends=True)
        row = next(i for i, line in enumerate(lines) if "`asset-drift`" in line)
        item = next(i for i, line in enumerate(lines) if line.startswith("8. **asset-drift**"))
        end = item + 1
        while lines[end].startswith("   "):
            end += 1
        return "".join(lines[:row] + lines[row + 1 : item] + lines[end:])

    def test_the_template_parses_and_lists_asset_drift(self):
        template = assets_mod.parse_catalog(self.template, "template")
        self.assertIn("asset-drift", template.rows)
        self.assertEqual(set(template.rows), set(template.questions))

    def test_a_missing_job_is_appended_and_nothing_else_changes(self):
        self.write_catalog(self.without_asset_drift())
        out = self.run_ok("check", "--ci", "none")
        self.assertIn("missing-job      asset-drift: not in MAINTENANCE.md", out)
        self.assertIn("summary   1 for `update` or `append-jobs`", out)
        self.assertIn("appended asset-drift as job 8, Last run -", self.run_ok("append-jobs"))
        self.assertEqual(self.catalog.read_text(encoding="utf-8"), self.template)

    def test_local_rows_and_history_stay_untouched(self):
        # A run date, a local-only job, and an edited cooldown survive; the new job is
        # numbered after the local one.
        local = self.without_asset_drift().replace(
            "| 2 | `doc-drift` | no | PR | 14d | - |", "| 2 | `doc-drift` | no | PR | 7d | 2026-10-08 |"
        )
        local = local.replace(
            "| 7 | `semantic-duplication` | no | Report | 30d | - |\n",
            "| 7 | `semantic-duplication` | no | Report | 30d | - |\n| 8 | `own-job` | no | Report | 7d | - |\n",
        )
        self.write_catalog(local)
        self.assertIn("as job 9", self.run_ok("append-jobs"))
        after = self.catalog.read_text(encoding="utf-8")
        self.assertIn("| 2 | `doc-drift` | no | PR | 7d | 2026-10-08 |", after)
        self.assertIn(
            "| 8 | `own-job` | no | Report | 7d | - |\n| 9 | `asset-drift` | yes | PR or report | 30d | - |\n",
            after,
        )
        self.assertIn("\n9. **asset-drift** - ", after)
        self.assertEqual(
            [line for line in after.splitlines() if "asset-drift" not in line and not line.startswith("   ")],
            [line for line in local.splitlines() if not line.startswith("   ")],
        )

    def test_changed_rows_and_questions_are_only_reported(self):
        changed = self.template.replace("| PR | 14d | - |", "| PR | 7d | - |", 1).replace(
            "Proven by running the", "Proven by reading the"
        )
        self.write_catalog(changed)
        out = self.run_ok("check", "--ci", "none")
        self.assertIn("changed-job      doc-drift: cooldown 7d here, 14d in the template", out)
        self.assertIn("changed-question doc-drift", out)
        self.assertIn("no template job is missing", self.run_ok("append-jobs"))
        self.assertEqual(self.catalog.read_text(encoding="utf-8"), changed)

    def test_append_dry_run_writes_nothing(self):
        self.write_catalog(self.without_asset_drift())
        self.assertIn("would append asset-drift", self.run_ok("append-jobs", "--dry-run"))
        self.assertEqual(self.catalog.read_text(encoding="utf-8"), self.without_asset_drift())

    def test_a_symlinked_catalog_is_not_written_through(self):
        with tempfile.TemporaryDirectory() as outside:
            elsewhere = Path(outside) / "MAINTENANCE.md"
            elsewhere.write_text(self.without_asset_drift(), encoding="utf-8")
            self.catalog.symlink_to(elsewhere)
            proc = run_script(self.repo, "append-jobs")
            self.assertEqual(proc.returncode, 4)
            self.assertIn("MAINTENANCE.md: is a symlink; not writing through it", proc.stderr)
            self.assertEqual(elsewhere.read_text(encoding="utf-8"), self.without_asset_drift())

    def test_an_unreadable_job_table(self):
        self.write_catalog("# MAINTENANCE\n\nno jobs here\n")
        out = self.run_ok("check", "--ci", "none")
        self.assertIn("catalog-unreadable MAINTENANCE.md: no '## Jobs' section.", out)
        proc = run_script(self.repo, "append-jobs")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("no '## Jobs' section", proc.stderr)


class Help(unittest.TestCase):
    def test_help_is_short_and_names_the_exit_codes(self):
        proc = run_script(ROOT, "--help")
        self.assertEqual(proc.returncode, 0)
        self.assertLess(len(proc.stdout.splitlines()), 25)
        self.assertIn("Exit codes:", proc.stdout)

    def test_docstring_points_to_the_plugin_wide_exit_code_table(self):
        self.assertIn(
            'Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md',
            assets_mod.__doc__,
        )


if __name__ == "__main__":
    unittest.main()
