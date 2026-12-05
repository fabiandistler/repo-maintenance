"""Guards the shipped CI templates.

maintenance-gate (#71): without a `version` input, zizmor-action runs whatever it treats
as `latest`, so an action bump silently moves zizmor and new audits can turn consumer
gates red. The template must pass an exact X.Y.Z, which deps-audit then tracks. The
bootstrap (references/bootstrap.md) runs that pin locally, where a uv cooldown in the
user's uv.toml (`exclude-newer`) would hide a release younger than the cooldown, so it
exempts the pin.

maintenance-deps-audit (#123): the weekly report step tolerates uv's exit 1 (findings)
only. Exit 2 (stale uv.lock, OSV or index unreachable) must fail the scheduled run, or
an empty SARIF reads as "no findings".

instruction-unicode (#127): both maintenance gates run the shipped script, so the character
set lives in that script only, and the GitHub job adds no third-party action.

ruff and bandit (#263): both gates run them through `uvx`, which takes the newest release
unless the call names one, so a ruff or bandit release could turn every installed gate red
with no change in the target repo. Both gates pin the same exact version; ruff's is the rev
of the ruff-pre-commit hook in the prek-hooks python fragment, so gate and hook agree.

What makes a gate block (its jobs, triggers, scopes and blocking steps) is pinned in
tests/test_gate_shape.py (#200).

Run: python3 -m unittest tests/test_gate_template.py
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = (
    ROOT / "plugins/repo-maintenance/skills/maintenance-run/references/bootstrap.md"
)
GATE = ROOT / "plugins/repo-maintenance/assets/ci/github-maintenance-gate.yml"
DEPS_AUDIT = ROOT / "plugins/repo-maintenance/assets/ci/github-deps-audit.yml"
AZURE_GATE = ROOT / "plugins/repo-maintenance/assets/ci/azure-maintenance-gate.yml"
PYTHON_HOOKS = (
    ROOT / "plugins/repo-maintenance/skills/prek-hooks/references/fragments/python.yaml"
)
UNICODE_RUN = "python3 scripts/maintenance-instruction-unicode.py"


def zizmor_step(workflow: str) -> str:
    """The zizmor-action step: its `uses:` line up to the next step or job."""
    match = re.search(
        r"^(\s*)(?:- )?uses: zizmorcore/zizmor-action@.*?(?=^\s*- |^\S|^  \S|\Z)",
        workflow,
        flags=re.MULTILINE | re.DOTALL,
    )
    if match is None:
        raise AssertionError(f"no zizmorcore/zizmor-action step in {GATE.name}")
    return match.group(0)


class ZizmorVersionPinned(unittest.TestCase):
    def test_zizmor_step_pins_an_exact_version(self):
        step = zizmor_step(GATE.read_text(encoding="utf-8"))
        self.assertRegex(step, r"(?m)^\s+version: ['\"]?\d+\.\d+\.\d+['\"]?\s*$")

    def test_skill_runs_the_pinned_zizmor_exempt_from_the_uv_cooldown(self):
        calls = [
            line
            for line in BOOTSTRAP.read_text(encoding="utf-8").splitlines()
            if "zizmor@" in line
        ]
        self.assertTrue(calls, f"no zizmor@<version> call in {BOOTSTRAP.name}")
        for line in calls:
            with self.subTest(line=line):
                self.assertRegex(
                    line, r"uvx --exclude-newer-package zizmor=false \S*zizmor@"
                )


def step_run(workflow: str, name: str) -> str:
    """The one-line `run:` of the step called NAME."""
    match = re.search(
        rf"^\s*- name: {re.escape(name)}\n(?:\s+(?!- )\S.*\n)*?\s+run: (.+)$",
        workflow,
        flags=re.MULTILINE,
    )
    if match is None:
        raise AssertionError(f"no one-line run: in step {name!r}")
    return match.group(1)


class DepsAuditReportStep(unittest.TestCase):
    """Runs the report step's command as GitHub does (bash -e) with a stub uv."""

    def run_step(self, uv_exit: int) -> int:
        command = step_run(DEPS_AUDIT.read_text(encoding="utf-8"), "uv audit (report)")
        with tempfile.TemporaryDirectory() as tmp:
            uv = Path(tmp, "uv")
            uv.write_text(f"#!/bin/sh\nexit {uv_exit}\n", encoding="utf-8")
            uv.chmod(0o755)
            env = {**os.environ, "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}"}
            return subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", command],
                cwd=tmp,
                env=env,
                check=False,
            ).returncode

    def test_clean_audit_passes(self):
        self.assertEqual(self.run_step(0), 0)

    def test_findings_pass_so_the_weekly_report_stays_green(self):
        self.assertEqual(self.run_step(1), 0)

    def test_a_uv_error_fails_the_scheduled_run(self):
        # uv exits 2 on a stale uv.lock under --locked and when OSV or the index is down.
        self.assertNotEqual(self.run_step(2), 0)


def github_job(workflow: str, name: str) -> str:
    """The job NAME: from its key under `jobs:` up to the next job or the end."""
    match = re.search(
        rf"^  {re.escape(name)}:\n.*?(?=^  \S|\Z)",
        workflow,
        flags=re.MULTILINE | re.DOTALL,
    )
    if match is None:
        raise AssertionError(f"no job {name!r}")
    return match.group(0)


class InstructionUnicodeInBothGates(unittest.TestCase):
    def test_github_gate_runs_the_script_with_checkout_as_its_only_action(self):
        job = github_job(GATE.read_text(encoding="utf-8"), "instruction-unicode")
        self.assertIn(f"run: {UNICODE_RUN}", job)
        actions = re.findall(r"uses: ([\w.-]+/[\w.-]+)@", job)
        self.assertEqual(actions, ["actions/checkout"])

    def test_azure_gate_runs_the_script(self):
        self.assertIn(UNICODE_RUN, AZURE_GATE.read_text(encoding="utf-8"))

    def test_neither_gate_repeats_the_character_list(self):
        for gate in (GATE, AZURE_GATE):
            with self.subTest(gate=gate.name):
                self.assertNotRegex(
                    gate.read_text(encoding="utf-8"), r"(?i)200B|\\u200b|FEFF|E0000"
                )


class SetupUvPin(unittest.TestCase):
    """setup-uv (#177): Dependabot does not read assets/ci/, so the shipped templates
    are bumped by hand. Both GitHub templates pin the same full commit SHA, and that is
    v10.4.2 (tag v10.4.2 -> 36300bab3f61b84e19f32b6bd26b7897f3c7e951).
    """

    PIN = "astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2"

    def test_both_github_templates_pin_setup_uv_v10_4_2(self):
        for workflow in (GATE, DEPS_AUDIT):
            with self.subTest(workflow=workflow.name):
                uses = re.findall(
                    r"uses: (astral-sh/setup-uv@.*)$",
                    workflow.read_text(encoding="utf-8"),
                    flags=re.MULTILINE,
                )
                self.assertEqual(uses, [self.PIN])


def uvx_versions(gate: Path, tool: str) -> list[str]:
    """The version of each `uvx TOOL[@VERSION]` call in GATE; "" for an unpinned call."""
    return re.findall(
        rf"\buvx {re.escape(tool)}(?:@(\S+))?\s", gate.read_text(encoding="utf-8")
    )


class RuffAndBanditPinned(unittest.TestCase):
    def test_each_gate_pins_one_exact_version_per_tool(self):
        for gate in (GATE, AZURE_GATE):
            for tool in ("ruff", "bandit"):
                with self.subTest(gate=gate.name, tool=tool):
                    versions = uvx_versions(gate, tool)
                    self.assertEqual(len(versions), 1, f"one uvx {tool} call")
                    self.assertRegex(versions[0], r"^\d+\.\d+\.\d+$")

    def test_both_gates_pin_the_same_versions(self):
        for tool in ("ruff", "bandit"):
            with self.subTest(tool=tool):
                self.assertEqual(
                    uvx_versions(GATE, tool), uvx_versions(AZURE_GATE, tool)
                )

    def test_ruff_is_the_python_fragment_hook_rev(self):
        match = re.search(
            r"repo: https://github\.com/astral-sh/ruff-pre-commit\n\s+rev: v(\S+)",
            PYTHON_HOOKS.read_text(encoding="utf-8"),
        )
        if match is None:
            raise AssertionError(f"no ruff-pre-commit rev in {PYTHON_HOOKS.name}")
        self.assertEqual(uvx_versions(GATE, "ruff"), [match.group(1)])


if __name__ == "__main__":
    unittest.main()
