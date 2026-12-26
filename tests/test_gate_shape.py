"""Guards the blocking shape of the shipped gate templates and this repo's own gate (#200).

#170 broke the gates on purpose: most weakened copies passed every check. These tests pin
what makes a gate block, per template in plugins/repo-maintenance/assets/ci/ and for
.github/workflows/maintenance-gate.yml (an adapted copy with its own job set): the job
set, the triggers with their branch and paths filters, no continue-on-error and no
swallowed exit code, the blocking steps line by line with their flags, and scopes no
wider than today. Action refs, the zizmor
`version`, the `uvx <tool>@<version>` pins of ruff and bandit, the
`--with deptry==<version>` pin and the Azure gitleaks
`version=`/`sha256=` are not pinned here (test_assets_pins.py, tests/test_gate_template.py
and the baseline's zizmor cover them), so a pin bump never needs an edit below.
tests/test_gate_mutations.py breaks each property on purpose and checks that this file
notices.

A deliberate change to a gate's triggers, jobs, scopes or blocking steps updates the
tables below in the same pull request.

Run: python3 -m unittest tests/test_gate_shape.py
"""

from __future__ import annotations

import re
import unittest
from dataclasses import dataclass, field
from pathlib import Path

from tests.gate_shape_support import (
    SWALLOWED,
    azure_step,
    azure_steps,
    block,
    children,
    code_lines,
    github_step,
    jobs_of,
    without_comment,
)
from tests.test_gate_one_job import AFTER_FAILURE, ONE_JOB, PYTHON_PROJECT, R_PACKAGE

ROOT = Path(__file__).resolve().parents[1]
UNICODE_RUN = "python3 scripts/maintenance-instruction-unicode.py"

CI = "plugins/repo-maintenance/assets/ci"
OWN_GATE = ".github/workflows/maintenance-gate.yml"


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


@dataclass(frozen=True)
class GithubGate:
    path: str
    jobs: list[str]
    # Event -> its body (dedented code lines); None leaves the body unchecked (schedule).
    events: dict[str, list[str] | None]
    # Job -> its scopes; a job missing here inherits the top-level `permissions`.
    permissions: dict[str, dict[str, str]]
    # Step name -> its code lines without pins: the blocking steps, checked line by line.
    steps: dict[str, list[str]] = field(default_factory=dict)
    # Step name -> what that step must contain to block.
    flags: dict[str, list[str]] = field(default_factory=dict)


TOP = "<top-level>"
READ = {"contents": "read"}


GITHUB_GATES = [
    # One job (#459): GitHub bills each job's minutes rounded up, so five short jobs
    # cost five minutes per run in a private repository.
    GithubGate(
        f"{CI}/github-maintenance-gate.yml",
        [ONE_JOB],
        {"pull_request": [], "push": ["branches: [main, master]"]},
        {
            TOP: READ,
            ONE_JOB: {"contents": "read", "actions": "read", "pull-requests": "read"},
        },
        {
            # gitleaks reads the history: one checkout for every step, all of it.
            "check out": [
                "- name: check out",
                "  with:",
                "    fetch-depth: 0",
                "    persist-credentials: false",
            ],
            "zizmor": [
                "- name: zizmor",
                "  with:",
                "    persona: regular",
                "    min-severity: medium",
                "    advanced-security: false",
                "    annotations: true",
            ],
            "gitleaks": [
                "- name: gitleaks",
                f"  if: {AFTER_FAILURE}",
                "  env:",
                "    GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}",
            ],
            "invisible characters in instruction files": [
                "- name: invisible characters in instruction files",
                f"  if: {AFTER_FAILURE}",
                f"  run: {UNICODE_RUN}",
            ],
            "ruff (default rules + project config)": [
                "- name: ruff (default rules + project config)",
                f"  if: {PYTHON_PROJECT}",
                "  run: uvx ruff check .",
            ],
            "bandit": [
                "- name: bandit",
                f"  if: {PYTHON_PROJECT}",
                "  run: uvx bandit -r . -q",
            ],
            "lintr": [
                "- name: lintr",
                f"  if: {R_PACKAGE}",
                "  run: |",
                (
                    "    Rscript -e 'l <- lintr::lint_package(); print(l);"
                    " if (length(l)) quit(status = 1)'"
                ),
            ],
        },
        {"zizmor": ["min-severity: medium"], "lintr": ["quit(status = 1)"]},
    ),
    GithubGate(
        f"{CI}/github-deps-audit.yml",
        ["deps-audit"],
        {
            "pull_request": ['paths: ["uv.lock", "pyproject.toml"]'],
            "schedule": None,
            "workflow_dispatch": [],
        },
        {TOP: READ},
        {
            "uv audit (blocking)": [
                "- name: uv audit (blocking)",
                "  if: hashFiles('uv.lock') != '' && github.event_name == 'pull_request'",
                "  run: uv audit --locked --preview-features audit-command",
            ],
        },
        {"uv audit (blocking)": ["--locked"]},
    ),
    GithubGate(
        f"{CI}/github-python-eol.yml",
        ["python-eol"],
        {
            "pull_request": ['paths: ["pyproject.toml", ".python-version"]'],
            "schedule": None,
            "workflow_dispatch": [],
        },
        {TOP: READ},
        {
            "Python end of life (blocking)": [
                "- name: Python end of life (blocking)",
                "  if: github.event_name == 'pull_request'",
                "  run: python3 scripts/maintenance-python-eol.py --mode block",
            ],
        },
        {"Python end of life (blocking)": ["--mode block"]},
    ),
    # Blocks on GPL / AGPL runtime dependencies (#425) and on missing or unused
    # dependencies (deptry, #426); the install step decides which dependencies count,
    # so it is pinned too. No schedule: licenses and imports do not drift.
    GithubGate(
        f"{CI}/github-licenses.yml",
        ["licenses"],
        {"pull_request": ['paths: ["pyproject.toml", "uv.lock"]']},
        {TOP: READ},
        {
            "install the runtime dependencies": [
                "- name: install the runtime dependencies",
                "  run: uv sync --locked --no-default-groups --no-install-project",
            ],
            "GPL / AGPL dependencies (blocking)": [
                "- name: GPL / AGPL dependencies (blocking)",
                (
                    "  run: uvx license-audit --policy weak-copyleft check"
                    " --no-fail-on-unknown"
                ),
            ],
            "missing / unused dependencies (blocking)": [
                "- name: missing / unused dependencies (blocking)",
                "  run: >-",
                "    uv run --no-sync --with deptry deptry . --no-ansi",
                "    --github-output --github-warning-errors DEP003",
                '    --json-output "$RUNNER_TEMP/deptry.json"',
                (
                    "    || jq -e 'all(.[]; .error.code == \"DEP003\")'"
                    ' "$RUNNER_TEMP/deptry.json"'
                ),
            ],
        },
        {
            "install the runtime dependencies": ["--locked"],
            "GPL / AGPL dependencies (blocking)": ["--policy weak-copyleft", " check"],
            "missing / unused dependencies (blocking)": [
                "--github-warning-errors DEP003\n",
                "|| jq -e",
            ],
        },
    ),
    # A report, not a gate: its triggers, jobs and scopes are pinned, its step is not.
    GithubGate(
        f"{CI}/github-new-deps.yml",
        ["new-deps"],
        {
            "pull_request": [
                'paths: ["pyproject.toml", "requirements*.txt", "DESCRIPTION"]'
            ]
        },
        {TOP: READ},
    ),
    GithubGate(
        OWN_GATE,
        ["secrets", "instruction-unicode", "baseline", "hooks"],
        {"pull_request": [], "push": ["branches: [main]"]},
        {TOP: READ, "secrets": {"contents": "read", "pull-requests": "read"}},
        {
            "gitleaks": [
                "- name: gitleaks",
                "  env:",
                "    GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}",
            ],
            "invisible characters in instruction files": [
                "- name: invisible characters in instruction files",
                "  run: >-",
                "    python3 plugins/repo-maintenance/assets/maintenance-instruction-unicode.py",
                "    --include docs/agents/weekly-maintenance-routine.md",
                "    --include docs/agents/target-repo-maintenance-routine.md",
                "    --include plugins/repo-maintenance/agents/job-runner.md",
            ],
            "Baseline": ["- name: Baseline", "  run: scripts/maintenance-baseline.sh"],
            "prek run --all-files": [
                "- name: prek run --all-files",
                "  run: |",
                "    prek=\"$(sed -n 's/^PREK=//p' scripts/maintenance-baseline.sh)\"",
                (
                    '    uvx "prek@${prek:?no PREK= line in scripts/maintenance-baseline.sh}"'
                    " run --all-files --show-diff-on-failure"
                ),
            ],
        },
    ),
]

# A command that cannot fail: `|| true`, `|| :`, `|| exit 0`, `|| (exit 0)`, `|| echo`,
# `set +e`, `; true`. Best effort: other forms (`|| /bin/true`, `! cmd`) are not matched,
# so the line-by-line step tables stay the authoritative check for the blocking steps.
RANK = {"none": 0, "read": 1, "write": 2}


def scopes(lines: list[str]) -> dict[str, str]:
    """A `permissions:` body as scope -> level; read-all/write-all as `*`."""
    if len(lines) == 1 and ":" not in lines[0]:
        level = lines[0].strip()
        return {
            "*": {"read-all": "read", "write-all": "write", "{}": "none"}.get(
                level, level
            )
        }
    out = {}
    for line in lines:
        scope, _, level = without_comment(line).partition(":")
        out[scope.strip()] = level.strip()
    return out


class GithubGateShape(unittest.TestCase):
    def test_job_set(self):
        for gate in GITHUB_GATES:
            with self.subTest(gate=gate.path):
                self.assertEqual(list(jobs_of(read(gate.path))), gate.jobs)

    def test_no_job_is_skipped_by_a_job_level_if(self):
        for gate in GITHUB_GATES:
            for job, lines in jobs_of(read(gate.path)).items():
                with self.subTest(gate=gate.path, job=job):
                    self.assertEqual(
                        [line for line in lines if line.startswith("if:")], []
                    )

    def test_events_branches_and_paths(self):
        for gate in GITHUB_GATES:
            with self.subTest(gate=gate.path):
                events = children(block(read(gate.path), "on"), 2)
                self.assertEqual(sorted(events), sorted(gate.events))
                for event, body in gate.events.items():
                    if body is not None:
                        self.assertEqual(
                            [line.strip() for line in events[event]], body, event
                        )

    def test_no_continue_on_error(self):
        for gate in GITHUB_GATES:
            with self.subTest(gate=gate.path):
                self.assertNotIn(
                    "continue-on-error", "\n".join(code_lines(read(gate.path)))
                )

    def test_no_command_swallows_its_exit_code(self):
        for gate in GITHUB_GATES:
            for line in code_lines(read(gate.path)):
                with self.subTest(gate=gate.path, line=line):
                    self.assertNotRegex(line, SWALLOWED)

    def test_blocking_steps_line_by_line(self):
        for gate in GITHUB_GATES:
            for name, expected in gate.steps.items():
                with self.subTest(gate=gate.path, step=name):
                    self.assertEqual(github_step(read(gate.path), name), expected)

    def test_blocking_flags(self):
        for gate in GITHUB_GATES:
            for name, flags in gate.flags.items():
                step = "\n".join(github_step(read(gate.path), name))
                for flag in flags:
                    with self.subTest(gate=gate.path, step=name, flag=flag):
                        self.assertIn(flag, step)

    def test_permissions_no_wider_than_today(self):
        for gate in GITHUB_GATES:
            workflow = read(gate.path)
            top = scopes(block(workflow, "permissions"))
            granted = {TOP: top}
            for job, lines in jobs_of(workflow).items():
                own = children(lines, 0).get("permissions")
                granted[job] = top if own is None else scopes(own)
            for job, actual in granted.items():
                allowed = gate.permissions.get(job, gate.permissions[TOP])
                with self.subTest(gate=gate.path, job=job):
                    self.assertNotIn("*", actual)
                    for scope, level in actual.items():
                        self.assertIn(scope, allowed)
                        self.assertLessEqual(RANK[level], RANK[allowed[scope]], scope)


AZURE = f"{CI}/azure-maintenance-gate.yml"
AZURE_STEPS = {
    "gitleaks (Secrets)": [
        "- script: |",
        "    set -e",
        "    version=<pin>",
        "    sha256=<pin>",
        '    tarball="gitleaks_${version}_linux_x64.tar.gz"',
        '    dir="$(mktemp -d)"',
        "    trap 'rm -rf -- \"${dir:?}\"' EXIT",
        (
            '    curl -fsSL -o "$dir/$tarball" '
            '"https://github.com/gitleaks/gitleaks/releases/download/v${version}/${tarball}"'
        ),
        '    echo "${sha256}  $dir/$tarball" | sha256sum -c -',
        '    tar -xzf "$dir/$tarball" -C "$dir" gitleaks',
        '    "$dir/gitleaks" detect --no-banner --redact --exit-code 1',
        '  displayName: "gitleaks (Secrets)"',
    ],
    "invisible characters (instruction files)": [
        f"- script: {UNICODE_RUN}",
        '  displayName: "invisible characters (instruction files)"',
    ],
    "ruff + bandit (Python)": [
        "- script: |",
        "    set -e",
        "    if [ -f pyproject.toml ] || [ -f requirements.txt ]; then",
        "      curl -LsSf https://astral.sh/uv/install.sh | sh",
        '      export PATH="$HOME/.local/bin:$PATH"',
        "      uvx ruff check .",
        "      uvx bandit -r . -q",
        "    else",
        '      echo "not a Python project - skipped"',
        "    fi",
        '  displayName: "ruff + bandit (Python)"',
    ],
    "lintr (R)": [
        "- script: |",
        "    set -e",
        "    if [ -f DESCRIPTION ]; then",
        """      Rscript -e 'install.packages("lintr", repos = "https://cloud.r-project.org")'""",
        "      Rscript -e 'l <- lintr::lint_package(); print(l); if (length(l)) quit(status = 1)'",
        "    else",
        '      echo "not an R package - skipped"',
        "    fi",
        '  displayName: "lintr (R)"',
    ],
}
AZURE_FLAGS = {
    "gitleaks (Secrets)": ["--exit-code 1", "curl -fsSL", "sha256sum -c -"],
    "lintr (R)": ["quit(status = 1)"],
}


class AzureGateShape(unittest.TestCase):
    """Azure runs a `script` step as `bash --noprofile --norc <file>`, without -e
    (CmdLine@2, microsoft/azure-pipelines-tasks Tasks/CmdLineV2/cmdline.ts): only the
    last command's exit code fails the step, so every multi-line script sets -e."""

    def test_triggers(self):
        pipeline = read(AZURE)
        for key in ("trigger", "pr"):
            with self.subTest(key=key):
                self.assertEqual(
                    [line.strip() for line in block(pipeline, key)],
                    ["branches:", "include: [main, master]"],
                )

    def test_step_set(self):
        names = [
            re.sub(r'^  displayName: "(.*)"$', r"\1", line)
            for step in azure_steps(read(AZURE))
            for line in step
            if line.startswith("  displayName:")
        ]
        self.assertEqual(names, list(AZURE_STEPS))

    def test_no_step_is_disabled_or_tolerated(self):
        for step in azure_steps(read(AZURE)):
            with self.subTest(step=step[0]):
                self.assertEqual(
                    [
                        line
                        for line in step
                        if re.match(r"\s*(?:continueOnError|condition|enabled):", line)
                    ],
                    [],
                )

    def test_no_command_swallows_its_exit_code(self):
        for line in code_lines(read(AZURE)):
            with self.subTest(line=line):
                self.assertNotRegex(line, SWALLOWED)

    def test_every_multi_line_script_sets_e(self):
        for step in azure_steps(read(AZURE)):
            if step[0] == "- script: |":
                with self.subTest(step=step[-1]):
                    self.assertEqual(step[1].strip(), "set -e")

    def test_steps_line_by_line(self):
        for name, expected in AZURE_STEPS.items():
            with self.subTest(step=name):
                self.assertEqual(azure_step(read(AZURE), name), expected)

    def test_blocking_flags(self):
        for name, flags in AZURE_FLAGS.items():
            step = "\n".join(azure_step(read(AZURE), name))
            for flag in flags:
                with self.subTest(step=name, flag=flag):
                    self.assertIn(flag, step)


if __name__ == "__main__":
    unittest.main()
