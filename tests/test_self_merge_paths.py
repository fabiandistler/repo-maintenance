"""Guards which files .github/self-merge-paths.txt lets merge without the maintainer's click.

A file is free when a plain pattern matches its whole path and no `!` pattern does
(fnmatch, `*` also matches `/`), as the list's header says.

Run: python3 -m unittest tests/test_self_merge_paths.py
"""

from __future__ import annotations

import fnmatch
import unittest
from pathlib import Path

PATH_LIST = Path(__file__).resolve().parents[1] / ".github/self-merge-paths.txt"


def is_free(path: str) -> bool:
    lines = [
        line.strip()
        for line in PATH_LIST.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    frees = [line for line in lines if not line.startswith("!")]
    holds = [line[1:] for line in lines if line.startswith("!")]
    return any(fnmatch.fnmatchcase(path, p) for p in frees) and not any(
        fnmatch.fnmatchcase(path, p) for p in holds
    )


class SelfMergePathsTest(unittest.TestCase):
    def test_pages_reports_and_tests_are_free(self) -> None:
        for path in (
            "README.md",
            "GLOSSARY.md",
            "docs/evals/maintenance-run/README.md",
            "maintenance/reports/2026-12-21-error-edges.md",
            "test/maintenance-scan.bats",
            "tests/test_runs_due.py",
        ):
            with self.subTest(path=path):
                self.assertTrue(is_free(path))

    def test_run_records_wait(self) -> None:
        # Run records decide when each job is next due (maintenance_assets/runs.py).
        self.assertFalse(is_free("maintenance/runs/2026-12-19-deps-audit.md"))

    def test_eval_fixtures_wait(self) -> None:
        for path in (
            "docs/evals/maintenance-run/fixtures/check-fails/expected.md",
            "docs/evals/maintenance-run/fixtures/repo/README.md",
            "docs/evals/prek-hooks/fixtures/repo/README.md",
        ):
            with self.subTest(path=path):
                self.assertFalse(is_free(path))

    def test_guard_tests_wait(self) -> None:
        for path in (
            "tests/test_factory_callers.py",
            "tests/test_factory_caller_inputs.py",
            "tests/test_review_workflow.py",
            "tests/test_plugin_manifests.py",
            "tests/test_report_auto_merge.py",
            "tests/test_self_merge_paths.py",
            "tests/test_gate_shape.py",
            "tests/test_assets_drift_gate_weakening.py",
        ):
            with self.subTest(path=path):
                self.assertFalse(is_free(path))

    def test_agent_instructions_wait(self) -> None:
        for path in ("AGENTS.md", "docs/CLAUDE.md", "plugins/x/.claude/settings.json"):
            with self.subTest(path=path):
                self.assertFalse(is_free(path))


if __name__ == "__main__":
    unittest.main()
