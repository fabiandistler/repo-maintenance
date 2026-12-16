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

gitleaks in the Azure gate (#377): the step downloads one pinned release, not
`releases/latest/download/...` (whose asset name lacks the version and 404s), and checks
its SHA-256 before it runs it. The version is the gitleaks hook rev of the prek-hooks
secrets fragment, so gate and hook agree.

curl (#377): without -f/--fail curl exits 0 on an HTTP error and hands the error page on,
so a step fails later with a misleading message (`gzip: stdin: not in gzip format`), or
not at all. Every curl call in the templates and in this repo's own gate passes it.

maintenance-licenses (#425): license-audit runs through `uvx` at one exact version, like
ruff and bandit. Its report step lists the runtime dependencies with an unknown license as
warning annotations and in the job summary, and never fails the job on them.

What makes a gate block (its jobs, triggers, scopes and blocking steps) is pinned in
tests/test_gate_shape.py (#200).

Run: python3 -m unittest tests/test_gate_template.py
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

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = (
    ROOT / "plugins/repo-maintenance/skills/maintenance-run/references/bootstrap.md"
)
GATE = ROOT / "plugins/repo-maintenance/assets/ci/github-maintenance-gate.yml"
DEPS_AUDIT = ROOT / "plugins/repo-maintenance/assets/ci/github-deps-audit.yml"
LICENSES = ROOT / "plugins/repo-maintenance/assets/ci/github-licenses.yml"
AZURE_GATE = ROOT / "plugins/repo-maintenance/assets/ci/azure-maintenance-gate.yml"
PYTHON_HOOKS = (
    ROOT / "plugins/repo-maintenance/skills/prek-hooks/references/fragments/python.yaml"
)
OWN_GATE = ROOT / ".github/workflows/maintenance-gate.yml"
SECRETS_HOOKS = (
    ROOT
    / "plugins/repo-maintenance/skills/prek-hooks/references/fragments/secrets.yaml"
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
    are bumped by hand. The GitHub templates that set up uv pin the same full commit SHA,
    and that is v10.4.2 (tag v10.4.2 -> 36300bab3f61b84e19f32b6bd26b7897f3c7e951).
    """

    PIN = "astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2"

    def test_github_templates_pin_setup_uv_v10_4_2(self):
        for workflow in (GATE, DEPS_AUDIT, LICENSES):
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


def azure_assignments(name: str) -> list[str]:
    """The value of each `NAME=VALUE` line in the Azure gate."""
    return re.findall(
        rf"^\s*{name}=(\S*)$",
        AZURE_GATE.read_text(encoding="utf-8"),
        flags=re.MULTILINE,
    )


class AzureGitleaksPinned(unittest.TestCase):
    def test_one_exact_version(self):
        versions = azure_assignments("version")
        self.assertEqual(len(versions), 1, "one version= line")
        self.assertRegex(versions[0], r"^\d+\.\d+\.\d+$")

    def test_the_version_is_the_secrets_fragment_hook_rev(self):
        match = re.search(
            r"repo: https://github\.com/gitleaks/gitleaks\n\s+rev: v(\S+)",
            SECRETS_HOOKS.read_text(encoding="utf-8"),
        )
        if match is None:
            raise AssertionError(f"no gitleaks rev in {SECRETS_HOOKS.name}")
        self.assertEqual(
            azure_assignments("version"),
            [match.group(1)],
            f"the gitleaks rev in {SECRETS_HOOKS.name} moved: bump version= and"
            f" sha256= in {AZURE_GATE.name} with it, the SHA-256 from the"
            " linux_x64 line of the release's gitleaks_<version>_checksums.txt",
        )

    def test_one_sha256_checked_before_the_binary_runs(self):
        hashes = azure_assignments("sha256")
        self.assertEqual(len(hashes), 1, "one sha256= line")
        self.assertRegex(hashes[0], r"^[0-9a-f]{64}$")
        gate = AZURE_GATE.read_text(encoding="utf-8")
        check = gate.find("| sha256sum -c -")
        self.assertNotEqual(check, -1, "sha256sum -c - checks the tarball")
        self.assertLess(check, gate.find("tar -xzf"))
        self.assertLess(check, gate.find('/gitleaks" detect'))

    def test_downloads_the_versioned_release_asset(self):
        gate = AZURE_GATE.read_text(encoding="utf-8")
        self.assertNotIn("releases/latest", gate)
        self.assertIn(
            "https://github.com/gitleaks/gitleaks/releases/download/v${version}/${tarball}",
            gate,
        )
        self.assertIn('tarball="gitleaks_${version}_linux_x64.tar.gz"', gate)

    def test_removes_download_directory_when_curl_fails(self):
        gate = AZURE_GATE.read_text(encoding="utf-8")
        before_display_name, _ = gate.split('    displayName: "gitleaks (Secrets)"', 1)
        script = before_display_name.rsplit("  - script: |\n", 1)[1]
        with tempfile.TemporaryDirectory() as temp_dir:
            download = subprocess.run(
                ["bash", "-c", "curl() { return 7; }\n" + script],
                env={**os.environ, "TMPDIR": temp_dir},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(download.returncode, 7, download.stderr)
            self.assertEqual(list(Path(temp_dir).iterdir()), [])


# A curl call without -f/--fail exits 0 on an HTTP error and hands the error page on,
# so the step fails later with a misleading message, or not at all (#377).
CURL = re.compile(r"(?:^|[\s;&|(`!{])curl\s")
# CURL and CURL_FAILS mirror the curl-needs-fail hook in
# plugins/repo-maintenance/skills/prek-hooks/references/fragments/shell.yaml: curl in
# command position needs -f or --fail(-with-body) before the next | ; or &. They differ
# in one point: curl_calls joins backslash continuations, which the line-based hook
# skips. A change to one rule needs the same change to the other.
CURL_FAILS = re.compile(
    r"(?:^|\s)(?:-[A-Za-z]*f[A-Za-z]*|--fail(?:-with-body)?)(?=\s|$)"
)


def curl_calls(text: str) -> list[str]:
    """Each curl call in TEXT: its code line with backslash continuations joined, cut at
    the next | ; or & (a later command's -f does not count)."""
    lines = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    joined = re.sub(r"\\\n\s*", " ", "\n".join(lines))
    return [
        "curl " + re.split(r"[|;&]", line[match.end() :])[0]
        for line in joined.splitlines()
        for match in CURL.finditer(re.sub(r"\s+#.*$", "", line))
    ]


class CurlFailsOnHttpErrors(unittest.TestCase):
    def test_every_curl_in_the_ci_templates_uses_fail(self):
        paths = sorted(AZURE_GATE.parent.glob("*.yml"))
        self.assertIn(AZURE_GATE, paths)
        for path in [*paths, OWN_GATE]:
            for call in curl_calls(path.read_text(encoding="utf-8")):
                with self.subTest(path=path.name, call=call):
                    self.assertRegex(call, CURL_FAILS)

    def test_the_azure_gate_downloads_with_curl(self):
        """Keeps the test above from passing on a gate whose curl calls it misses."""
        self.assertEqual(len(curl_calls(AZURE_GATE.read_text(encoding="utf-8"))), 2)

    def test_curl_calls_sees_calls_without_fail(self):
        calls = curl_calls(
            "    curl -sSL URL \\\n      | tar -xz\n"
            "    x=$(curl -s URL)\n"
            "    curl URL | tar -xzf -\n"
            "    curl -fsSL URL\n"
            "    curl -s --fail URL\n"
        )
        self.assertEqual(
            [bool(CURL_FAILS.search(call)) for call in calls],
            [False, False, False, True, True],
        )


if __name__ == "__main__":
    unittest.main()
