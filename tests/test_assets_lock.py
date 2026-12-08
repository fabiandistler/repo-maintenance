"""Offline tests for maintenance-assets.py: copy states against the lock (`check`, `update`).

Run: python3 -m unittest tests/test_assets_lock.py
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tests.asset_support import (
    GATE,
    LOCK_HEADER,
    NEWER_SHA,
    PLUGIN,
    SCANNER,
    SHA,
    TempRepo,
    run_script,
    sha256,
)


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
        self.assertIn(
            f"lock      maintenance/assets.lock: {len(self.lock_rows())} rows", out
        )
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

    def test_a_row_hash_above_the_copy_hash_is_unlocked(self):
        # A row hash larger in string order than the copy's must not read as current.
        rows = self.lock_rows()
        rows[SCANNER][3] = "f" * 64
        self.write_lock(*(tuple(row) for row in rows.values()))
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
        self.assertEqual(
            states[".github/workflows/maintenance-deps-audit.yml"], "absent"
        )
        self.assertEqual(states[SCANNER], "symlink")
        self.assertEqual(states["scripts/old.sh"], "retired")

    def test_a_malformed_lock_exits_3_naming_line_and_field(self):
        lock = self.repo / "maintenance/assets.lock"
        for text, message in (
            ("path\tsource\n", "line 1: expected the tab-separated header"),
            (LOCK_HEADER + "a\tb\tc\n", "line 2: expected 4 tab-separated fields"),
            (LOCK_HEADER + f"a\tb\t{SHA}\tsecret-value\n", "line 2: field sha256"),
            (
                LOCK_HEADER + f"a\tb\tsecret-value\t{'0' * 64}\n",
                "line 2: field plugin_sha",
            ),
            (
                LOCK_HEADER + f"a\tb\t{SHA}\t{'0' * 64}\n" * 2,
                "line 3: field path repeats",
            ),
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
        self.assertEqual(
            self.scanner.stat().st_mode & 0o777, 0o700, "the file keeps its mode"
        )
        self.assertEqual(
            self.lock_rows()[SCANNER][2:], [NEWER_SHA, sha256(self.plugin_scanner)]
        )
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
                proc = run_script(
                    self.repo, "update", "--plugin-sha", NEWER_SHA, SCANNER, path
                )
                self.assertEqual(proc.returncode, 4)
                self.assertIn(f"{path}: {reason}", proc.stderr)
                self.assertEqual(self.scanner.read_bytes(), b"old scanner\n")
                self.assertEqual(
                    (self.repo / "maintenance/assets.lock").read_bytes(), lock_before
                )

    def test_an_unknown_path_does_not_stop_the_check_of_the_next(self):
        # #298: every refused path is named, not only the first.
        (self.repo / GATE).write_text("name: own gate\n", encoding="utf-8")
        proc = run_script(
            self.repo, "update", "--plugin-sha", NEWER_SHA, "README.md", GATE
        )
        self.assertEqual(proc.returncode, 4)
        self.assertIn("README.md: not a target in the plugin's asset list", proc.stderr)
        self.assertIn(
            f"{GATE}: adapted; only outdated or unlocked copies are updated",
            proc.stderr,
        )

    def test_an_outdated_copy_in_a_symlinked_directory_is_refused(self):
        # #298: write_refusals checks the targets of the outdated copies, here the
        # scanner, whose directory is a symlink; the gate is unlocked and stays allowed.
        self.scanner.write_bytes(b"old scanner\n")
        self.lock_scanner_as(b"old scanner\n")
        lock = self.repo / "maintenance/assets.lock"
        rows = self.lock_rows()
        del rows[GATE]
        self.write_lock(*(tuple(row) for row in rows.values()))
        lock_before = lock.read_bytes()
        with tempfile.TemporaryDirectory() as outside:
            moved = Path(outside) / "scripts"
            (self.repo / "scripts").rename(moved)
            (self.repo / "scripts").symlink_to(moved)
            proc = run_script(
                self.repo, "update", "--plugin-sha", NEWER_SHA, GATE, SCANNER
            )
            self.assertEqual(proc.returncode, 4, proc.stdout)
            self.assertEqual(
                proc.stderr.strip(),
                f"{SCANNER}: parent directory scripts is a symlink; "
                "not writing through it",
            )
            self.assertEqual(
                (moved / "maintenance-scan.sh").read_bytes(), b"old scanner\n"
            )
            self.assertEqual(lock.read_bytes(), lock_before)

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
            self.assertIn(
                "maintenance/assets.lock: parent directory maintenance is a symlink",
                proc.stderr,
            )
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
        self.assertEqual(
            (self.repo / "maintenance/assets.lock").read_bytes(), lock_before
        )


if __name__ == "__main__":
    unittest.main()
