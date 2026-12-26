"""Offline tests for maintenance-assets.py: workflow pins belong to the target repo.

Run: python3 -m unittest tests/test_assets_pins.py
"""

from __future__ import annotations

import unittest

from tests.asset_support import (
    GATE,
    NEWER_SHA,
    PLUGIN,
    SCANNER,
    SHA,
    TempRepo,
    asset_list,
    lock,
    run_script,
    sha256,
)


class Pins(TempRepo):
    """Workflow pins belong to the target repo: Dependabot moves them, `update` keeps them."""

    CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1"
    BUMPED = "actions/checkout@" + "1" * 40 + " # v8.0.0"
    GITLEAKS = (
        "        uses: gitleaks/gitleaks-action@e0c47f4f8be36e29cdc102c57e68cb5cbf0e8d1e"
        " # v3.0.0\n"
    )

    def setUp(self):
        super().setUp()
        self.run_ok("copy", "--ci", "github", "--plugin-sha", SHA)
        self.gate = self.repo / GATE
        self.plugin_gate = (PLUGIN / "assets/ci/github-maintenance-gate.yml").read_text(
            encoding="utf-8"
        )
        self.assertEqual(
            self.plugin_gate.count(self.CHECKOUT),
            1,
            "fixture: checkout is used once",
        )
        self.assertEqual(
            self.plugin_gate.count(self.GITLEAKS), 1, "fixture: gitleaks is used once"
        )

    def copied_from_older_plugin(self, older: str, repo_version: str) -> None:
        """The gate as copied from an older plugin, then changed here to repo_version."""
        rows = self.lock_rows()
        older_print = lock.fingerprint(
            asset_list.BY_TARGET[GATE], older.encode("utf-8")
        )
        rows[GATE] = [GATE, "assets/ci/github-maintenance-gate.yml", SHA, older_print]
        self.write_lock(*(tuple(row) for row in rows.values()))
        self.gate.write_text(repo_version, encoding="utf-8")

    def test_a_pin_only_difference_is_unchanged(self):
        self.gate.write_text(
            self.plugin_gate.replace(self.CHECKOUT, self.BUMPED), encoding="utf-8"
        )
        self.assertEqual(self.states()[GATE], "current")
        older = "# an older plugin version\n" + self.plugin_gate
        self.copied_from_older_plugin(older, older.replace(self.CHECKOUT, self.BUMPED))
        self.assertEqual(self.states()[GATE], "outdated")

    def test_an_update_keeps_the_repos_pins(self):
        older = "# an older plugin version\n" + self.plugin_gate
        self.copied_from_older_plugin(older, older.replace(self.CHECKOUT, self.BUMPED))
        self.run_ok("update", "--plugin-sha", NEWER_SHA, GATE)
        self.assertEqual(
            self.gate.read_text(encoding="utf-8"),
            self.plugin_gate.replace(self.CHECKOUT, self.BUMPED),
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
        # The gate checks out once (#459); an older version with a second checkout.
        older = (
            "# an older plugin version\n"
            + self.plugin_gate
            + f"      - uses: {self.CHECKOUT}\n"
        )
        twice = older.replace(self.CHECKOUT, self.BUMPED, 1)
        self.copied_from_older_plugin(older, twice)
        self.assertEqual(self.states()[GATE], "pinned-twice")
        proc = run_script(self.repo, "update", "--plugin-sha", NEWER_SHA, GATE)
        self.assertEqual(proc.returncode, 4)
        self.assertIn(
            f"{GATE}: pinned-twice; only outdated or unlocked copies are updated",
            proc.stderr,
        )
        self.assertEqual(self.gate.read_text(encoding="utf-8"), twice)

    def test_only_remote_action_pins_are_normalized(self):
        gate = asset_list.BY_TARGET[GATE]
        for local_use in (
            "      - uses: ./.github/actions/setup@v1\n",
            "      - uses: docker://alpine@v1\n",
        ):
            with self.subTest(use=local_use):
                moved = local_use.replace("@v1", "@v2").encode("utf-8")
                self.assertNotEqual(
                    lock.fingerprint(gate, local_use.encode("utf-8")),
                    lock.fingerprint(gate, moved),
                )
        scanner = asset_list.BY_TARGET[SCANNER]
        script = b"uses: actions/checkout@v1 # v1\n"
        self.assertEqual(
            lock.fingerprint(scanner, script), sha256(script), "scripts hash raw"
        )


if __name__ == "__main__":
    unittest.main()
