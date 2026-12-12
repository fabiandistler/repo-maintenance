"""Shared fixtures for the maintenance-assets.py tests (tests/test_assets_*.py).

The CLI runs against the real plugin assets in throwaway Git repos.
"""

from __future__ import annotations

import ast
import hashlib
import re
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/repo-maintenance"
SCRIPT = PLUGIN / "assets/maintenance-assets.py"
SKILL = PLUGIN / "skills/maintenance-run/SKILL.md"
BOOTSTRAP = PLUGIN / "skills/maintenance-run/references/bootstrap.md"
TEMPLATE = PLUGIN / "assets/MAINTENANCE.template.md"
JOB_RUNNER = PLUGIN / "agents/job-runner.md"
# The script imports its maintenance_assets package from its own directory, as `python3
# maintenance-assets.py` puts that directory first on sys.path.
sys.path.insert(0, str(SCRIPT.parent))
from maintenance_assets import asset_list, catalog, lock

# Files under assets/ that are not copied into target repos, with the reason; a key ending
# in / covers the directory.
NOT_COPIED = {
    "assets/maintenance-assets.py": "runs from the plugin",
    "assets/maintenance_assets/": "imported by maintenance-assets.py",
    "assets/maintenance-runs.py": "runs from the plugin",
}
SHA = "7d63597a2ec6"
NEWER_SHA = "0123456789ab"
LOCK_HEADER = "path\tsource\tplugin_sha\tsha256\n"
SCANNER = "scripts/maintenance-scan.sh"
SCANNER_SIBLINGS = (
    "scripts/maintenance-scan-update-automation.sh",
    "scripts/maintenance-scan-mutation.sh",
)
GATE = ".github/workflows/maintenance-gate.yml"


def newest_job(template: str) -> str:
    """The template's last job: the one a repo bootstrapped before it existed lacks."""
    return list(catalog.parse_catalog(template, "template").rows)[-1]


def without_job(template: str, job: str) -> str:
    """The catalog template without JOB's row and open question, as a target repo that
    was bootstrapped before the job existed has it (#236, #362)."""
    lines = template.splitlines(keepends=True)
    row = next(
        i
        for i, line in enumerate(lines)
        if line.startswith("| ") and f"`{job}`" in line
    )
    item = next(
        i
        for i, line in enumerate(lines)
        if re.match(rf"\d+\. \*\*{re.escape(job)}\*\*", line)
    )
    end = item + 1
    while end < len(lines) and lines[end].startswith("   "):
        end += 1
    return "".join(lines[:row] + lines[row + 1 : item] + lines[end:])


def without_newest_job(template: str) -> str:
    """The catalog template without its last job: `append-jobs` restores it exactly."""
    return without_job(template, newest_job(template))


def cli_docstring() -> str:
    """The module docstring of the script, which is not importable under its own name."""
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    return ast.get_docstring(tree) or ""


def run_script(
    cwd: Path, *args: str, script: Path = SCRIPT, python: str = sys.executable
) -> subprocess.CompletedProcess[str]:
    """Run maintenance-assets.py, or the copy of it at `script`, with cwd as target repo."""
    return subprocess.run(
        [python, str(script), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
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
        lines = (
            (self.repo / "maintenance/assets.lock")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        return {line.split("\t")[0]: line.split("\t") for line in lines[1:]}

    def write_lock(self, *rows: Sequence[str]) -> None:
        lock = self.repo / "maintenance/assets.lock"
        lock.parent.mkdir(exist_ok=True)
        lock.write_text(
            LOCK_HEADER + "".join("\t".join(r) + "\n" for r in rows), encoding="utf-8"
        )

    def states(self) -> dict[str, str]:
        """path -> state from `check --ci github`."""
        out = self.run_ok("check", "--ci", "github")
        return {
            m[2]: m[1]
            for m in re.finditer(r"^([\w-]+) +(\S+) <- ", out, flags=re.MULTILINE)
        }


# What the test modules import from here; the three modules are re-exported so the tests
# import them only after the sys.path line above has run.
__all__ = [
    "BOOTSTRAP",
    "GATE",
    "JOB_RUNNER",
    "LOCK_HEADER",
    "NEWER_SHA",
    "NOT_COPIED",
    "PLUGIN",
    "ROOT",
    "SCANNER",
    "SCRIPT",
    "SHA",
    "SKILL",
    "TEMPLATE",
    "TempRepo",
    "asset_list",
    "catalog",
    "cli_docstring",
    "lock",
    "newest_job",
    "run_script",
    "sha256",
    "without_job",
    "without_newest_job",
]
