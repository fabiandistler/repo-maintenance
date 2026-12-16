"""Guards the licenses workflow, plugins/repo-maintenance/assets/ci/github-licenses.yml.

maintenance-licenses (#425): license-audit runs through `uvx` at one exact version, like
ruff and bandit in the maintenance gate. Its report step lists the runtime dependencies
with an unknown license as warning annotations and in the job summary, and never fails the
job on them.

The same workflow's deptry step (#426) runs deptry at one exact version inside the
project's environment. On deptry's exit 1 it fails unless every finding is DEP003
(transitive), and it fails when deptry wrote no report. It passes no option that would
override the repo's [tool.deptry] table, so a per-repo ignore silences a finding.

What makes the workflow block (its job, triggers, scopes and blocking steps) is pinned in
tests/test_gate_shape.py; its setup-uv pin in tests/test_gate_template.py.

Run: python3 -m unittest tests/test_gate_licenses.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import ClassVar

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = (
    ROOT / "plugins/repo-maintenance/skills/maintenance-run/references/bootstrap.md"
)
LICENSES = ROOT / "plugins/repo-maintenance/assets/ci/github-licenses.yml"


def uvx_versions(gate: Path, tool: str) -> list[str]:
    """The version of each `uvx TOOL[@VERSION]` call in GATE; "" for an unpinned call."""
    return re.findall(
        rf"\buvx {re.escape(tool)}(?:@(\S+))?\s", gate.read_text(encoding="utf-8")
    )


def step_script(workflow: str, name: str) -> str:
    """The `run: |` block of the step called NAME, dedented."""
    match = re.search(
        rf"^( *)- name: {re.escape(name)}\n"
        rf"(?:\1  (?!run:)\S.*\n)*\1  run: \|\n((?:\1    .*\n|\n)+)",
        workflow,
        flags=re.MULTILINE,
    )
    if match is None:
        raise AssertionError(f"no `run: |` in step {name!r}")
    return textwrap.dedent(match.group(2))


class LicensesGate(unittest.TestCase):
    REPORT = "unknown licenses (report)"

    def test_license_audit_is_pinned_to_one_exact_version(self):
        versions = set(uvx_versions(LICENSES, "license-audit"))
        self.assertEqual(len(versions), 1, versions)
        self.assertRegex(versions.pop(), r"^\d+\.\d+\.\d+$")

    def test_bootstrap_runs_the_gates_install_and_check_commands(self):
        """The bootstrap lists pre-existing GPL/AGPL dependencies in the init PR, so it
        runs the gate's own install and check commands."""
        workflow = LICENSES.read_text(encoding="utf-8")
        bootstrap = BOOTSTRAP.read_text(encoding="utf-8")
        install = "uv sync --locked --no-default-groups --no-install-project"
        check = "--policy weak-copyleft check --no-fail-on-unknown"
        for command in (install, check):
            self.assertIn(command, workflow)
            self.assertIn(command, bootstrap)
        self.assertIn(f"uvx license-audit@<version> {check}", bootstrap)

    def test_the_report_step_runs_before_the_blocking_step(self):
        workflow = LICENSES.read_text(encoding="utf-8")
        self.assertLess(
            workflow.index(f"- name: {self.REPORT}"),
            workflow.index("- name: GPL / AGPL dependencies (blocking)"),
        )

    def run_report(self, packages: list[dict]) -> tuple[int, str, str]:
        """Runs the report step as GitHub does (bash -e) with a stub uvx printing
        license-audit's `analyze --format json` shape (schema_version 2)."""
        script = step_script(LICENSES.read_text(encoding="utf-8"), self.REPORT)
        analysis = {"schema_version": 2, "packages": packages, "policy_passed": False}
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "analysis.json").write_text(json.dumps(analysis), "utf-8")
            uvx = Path(tmp, "uvx")
            uvx.write_text(f'#!/bin/sh\ncat "{tmp}/analysis.json"\n', encoding="utf-8")
            uvx.chmod(0o755)
            summary = Path(tmp, "summary.md")
            env = {
                **os.environ,
                "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}",
                "RUNNER_TEMP": tmp,
                "GITHUB_STEP_SUMMARY": str(summary),
            }
            proc = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            return proc.returncode, proc.stdout, summary.read_text("utf-8")

    @staticmethod
    def package(name: str, category: str, declared: str | None = None) -> dict:
        return {
            "name": name,
            "version": "1.0",
            "license_expression": "UNKNOWN" if category == "unknown" else "MIT",
            "declared_license": declared,
            "category": category,
        }

    def test_unknown_licenses_are_annotated_and_summarized_without_failing(self):
        code, out, summary = self.run_report(
            [
                self.package("requests", "permissive"),
                self.package("gpl-pkg", "strong-copyleft"),
                self.package("odd-pkg", "unknown", "Custom | terms"),
                self.package("bare-pkg", "unknown"),
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            [line.split("::")[2].split(" ")[0] for line in out.splitlines()],
            ["odd-pkg", "bare-pkg"],
        )
        self.assertTrue(out.startswith("::warning title=unknown license::"))
        self.assertIn("| odd-pkg | 1.0 | Custom \\| terms |", summary)
        self.assertIn("| bare-pkg | 1.0 | none |", summary)
        self.assertNotIn("requests", summary)
        self.assertNotIn("gpl-pkg", summary)

    def test_no_unknown_license_says_so(self):
        code, out, summary = self.run_report([self.package("requests", "permissive")])
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(summary, "No runtime dependency with an unknown license.\n")


def folded_step(workflow: str, name: str) -> str:
    """The `run: >-` command of the step called NAME, folded into one line."""
    match = re.search(
        rf"^( *)- name: {re.escape(name)}\n"
        rf"(?:\1  (?!run:)\S.*\n)*\1  run: >-\n((?:\1    \S.*\n)+)",
        workflow,
        flags=re.MULTILINE,
    )
    if match is None:
        raise AssertionError(f"no `run: >-` in step {name!r}")
    return " ".join(line.strip() for line in match.group(2).splitlines())


class DeptryStep(unittest.TestCase):
    """Missing or unused dependencies fail the licenses workflow (#426)."""

    NAME = "missing / unused dependencies (blocking)"
    # The options the step may pass: none of them overrides a [tool.deptry] key.
    OPTIONS: ClassVar[set[str]] = {
        "--no-sync",
        "--with",
        "--no-ansi",
        "--github-output",
        "--github-warning-errors",
        "--json-output",
    }

    def command(self) -> str:
        return folded_step(LICENSES.read_text(encoding="utf-8"), self.NAME)

    def test_deptry_is_pinned_to_one_exact_version(self):
        versions = re.findall(r"--with deptry(\S*)", self.command())
        self.assertEqual(len(versions), 1, versions)
        self.assertRegex(versions[0], r"^==\d+\.\d+\.\d+$")

    def test_it_runs_after_the_install_in_the_projects_environment(self):
        workflow = LICENSES.read_text(encoding="utf-8")
        self.assertLess(
            workflow.index("- name: install the runtime dependencies"),
            workflow.index(f"- name: {self.NAME}"),
        )
        self.assertTrue(self.command().startswith("uv run --no-sync --with deptry=="))

    def test_bootstrap_runs_the_gates_deptry_command(self):
        """The bootstrap lists pre-existing findings in the init PR with the gate's own
        command, after the gate's install command."""
        bootstrap = BOOTSTRAP.read_text(encoding="utf-8")
        run = "uv run --no-sync --with deptry==<version> deptry ."
        self.assertIn(run, bootstrap)
        self.assertTrue(
            re.sub(r"deptry==\S+", "deptry==<version>", self.command()).startswith(
                f"{run} "
            )
        )
        self.assertLess(
            bootstrap.index("uv sync --locked --no-default-groups"),
            bootstrap.index(run),
        )

    def test_no_option_overrides_the_repos_deptry_table(self):
        """A per-repo [tool.deptry] ignore only works if the gate passes no CLI option
        for the same key: deptry lets the command line replace the table's value."""
        deptry_args = self.command().split(" deptry . ", 1)[1].split(" || ")[0]
        uv_args = self.command().split(" deptry . ", 1)[0]
        options = set(re.findall(r"(?:^|\s)(-{1,2}[\w-]+)", f"{uv_args} {deptry_args}"))
        self.assertLessEqual(options, self.OPTIONS)

    def run_step(self, findings: list[dict] | None, exit_code: int) -> int:
        """Runs the step as GitHub does (bash -e) with a stub uv standing in for deptry:
        it writes FINDINGS as deptry's --json-output (none if None) and exits EXIT_CODE."""
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "findings.json").write_text(json.dumps(findings), "utf-8")
            write = "" if findings is None else f'cp "{tmp}/findings.json" "$out"\n'
            uv = Path(tmp, "uv")
            uv.write_text(
                "#!/bin/sh\n"
                'while [ "$#" -gt 0 ]; do\n'
                '  [ "$1" = --json-output ] && out="$2"\n'
                "  shift\n"
                "done\n"
                f"{write}exit {exit_code}\n",
                encoding="utf-8",
            )
            uv.chmod(0o755)
            env = {
                **os.environ,
                "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}",
                "RUNNER_TEMP": tmp,
            }
            return subprocess.run(
                [
                    "bash",
                    "--noprofile",
                    "--norc",
                    "-eo",
                    "pipefail",
                    "-c",
                    self.command(),
                ],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            ).returncode

    @staticmethod
    def finding(code: str, module: str) -> dict:
        return {
            "error": {"code": code, "message": f"{module}: {code}"},
            "module": module,
            "location": {"file": "pyproject.toml", "line": 1, "column": None},
        }

    def test_an_unused_dependency_fails_and_its_removal_passes(self):
        self.assertEqual(self.run_step([self.finding("DEP002", "requests")], 1), 1)
        self.assertEqual(self.run_step([], 0), 0)

    def test_an_undeclared_import_fails(self):
        self.assertEqual(self.run_step([self.finding("DEP001", "httpx")], 1), 1)

    def test_every_other_finding_but_a_transitive_one_fails(self):
        for code in ("DEP004", "DEP005"):
            with self.subTest(code=code):
                self.assertEqual(self.run_step([self.finding(code, "x")], 1), 1)

    def test_a_transitive_import_is_reported_not_failed(self):
        self.assertEqual(self.run_step([self.finding("DEP003", "urllib3")], 1), 0)
        mixed = [self.finding("DEP003", "urllib3"), self.finding("DEP001", "httpx")]
        self.assertEqual(self.run_step(mixed, 1), 1)
        self.assertIn("--github-warning-errors DEP003 ", self.command())

    def test_a_crash_without_a_report_fails(self):
        self.assertNotEqual(self.run_step(None, 2), 0)


if __name__ == "__main__":
    unittest.main()
