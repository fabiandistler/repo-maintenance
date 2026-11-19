"""Guards the six callers of the software factory's reusable workflows (#153, #162).

Each caller runs a workflow of fabiandistler/agents in this repository, four of them with
CLAUDE_CODE_OAUTH_TOKEN, so what a later edit could silently widen is checked here: the
events that start a caller, the scopes it grants, the agents commit it pins and how it
passes the secret. Also checked: the inputs that tie the callers to this repository, such
as the PR review leaving maintenance PRs to maintenance-pr-review.yml, Rework running the
implementer's checks and Fix watching exactly this repository's factory callers. What the called
workflows do is tested in agents; the first live runs after the merge are the acceptance.

Run: python3 -m unittest tests/test_factory_callers.py
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from dataclasses import dataclass
from pathlib import Path

from tests.test_gate_template import github_job
from tests.test_review_workflow import run_script, top_level, unicode_gate_scans

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
BASELINE = ROOT / "scripts/maintenance-baseline.sh"
FACTORY = "fabiandistler/agents/.github/workflows/"
SECRET = "CLAUDE_CODE_OAUTH_TOKEN"


@dataclass(frozen=True)
class Caller:
    called: str
    job: str
    # Event -> its `types:` list, or None for an event without one.
    triggers: dict[str, list[str] | None]
    # The calling job's scopes: agents ADR-0018's table, plus statuses: write for
    # the PR review's pr-review/verdict status (amended 2026-11-14).
    permissions: dict[str, str]
    takes_secret: bool = True
    # The trigger zizmor rates as dangerous-triggers, whose line carries the one ignore.
    dangerous_trigger: str | None = None


CALLERS = {
    "triage-label.yml": Caller(
        "factory-triage-label.yml",
        "label",
        {"issues": ["opened"]},
        {"issues": "write"},
        takes_secret=False,
    ),
    "issue-triage.yml": Caller(
        "factory-issue-triage.yml",
        "triage",
        {"issues": ["opened", "labeled"], "workflow_dispatch": None},
        {"contents": "read", "issues": "write"},
    ),
    "pr-review.yml": Caller(
        "factory-pr-review.yml",
        "pr-review",
        {
            "pull_request_target": [
                "opened",
                "synchronize",
                "reopened",
                "ready_for_review",
                "labeled",
            ],
            "workflow_dispatch": None,
        },
        {
            "contents": "write",
            "pull-requests": "write",
            "issues": "write",
            "statuses": "write",
        },
        dangerous_trigger="pull_request_target",
    ),
    "implementer.yml": Caller(
        "factory-implementer.yml",
        "implement",
        {"issues": ["labeled"], "workflow_dispatch": None},
        {"contents": "read", "actions": "write", "id-token": "write"},
    ),
    "rework.yml": Caller(
        "factory-rework.yml",
        "rework",
        {"workflow_run": ["completed"], "workflow_dispatch": None},
        {
            "contents": "read",
            "actions": "read",
            "pull-requests": "write",
            "issues": "write",
            "id-token": "write",
        },
        dangerous_trigger="workflow_run",
    ),
    "fix-task.yml": Caller(
        "factory-fix-task.yml",
        "file",
        {"workflow_run": ["completed"], "workflow_dispatch": None},
        {"issues": "write", "actions": "read", "checks": "read"},
        takes_secret=False,
        dangerous_trigger="workflow_run",
    ),
}


def read(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def job_block(job: str, block: str) -> dict[str, str]:
    """The `key: value` lines under BLOCK (with, secrets, permissions) of a JOB text.

    A `key: |` value is the literal block below it, dedented.
    """
    match = re.search(rf"(?m)^    {block}:\n((?:      .*\n)*)", job)
    if match is None:
        return {}
    return {
        key: textwrap.dedent(body) if value == "|" else value
        for key, value, body in re.findall(
            r"(?m)^      ([\w-]+): (.+)\n((?:        .*\n)*)", match.group(1)
        )
    }


def name(workflow: str) -> str:
    """The workflow's top-level `name:`."""
    (value,) = re.findall(r"(?m)^name: (.+)$", workflow)
    return value


def workflow_run_sources(workflow: str) -> list[str]:
    """The `workflows:` list of the `workflow_run` trigger."""
    (sources,) = re.findall(r"(?m)^    workflows: \[(.*)\]$", top_level(workflow, "on"))
    return [source.strip() for source in sources.split(",")]


def triggers(workflow: str) -> dict[str, list[str] | None]:
    """The events under `on:` and their `types:` lists."""
    events: dict[str, list[str] | None] = {}
    for line in top_level(workflow, "on").splitlines()[1:]:
        if event := re.match(r"^  ([\w-]+):", line):
            events[event.group(1)] = None
        elif types := re.match(r"^    types: \[(.*)\]$", line):
            events[list(events)[-1]] = [t.strip() for t in types.group(1).split(",")]
    return events


def callers() -> list[tuple[str, Caller, str, str]]:
    """Each caller's file name, expectations, workflow text and calling job's text."""
    return [
        (name, caller, read(name), github_job(read(name), caller.job))
        for name, caller in CALLERS.items()
    ]


# The one `uses:` line of a caller: the factory workflow at a full commit SHA, commented
# with branch and date in several words (instructions/review-standards.md, rule 3).
PIN = re.compile(
    rf"(?m)^    uses: {re.escape(FACTORY)}([\w.-]+)@([0-9a-f]{{40}})"
    r" # agents main, (\d{4}-\d{2}-\d{2})$"
)


class Trigger(unittest.TestCase):
    def test_each_caller_starts_only_on_its_events(self):
        for name, caller, workflow, _ in callers():
            with self.subTest(caller=name):
                self.assertEqual(triggers(workflow), caller.triggers)

    def test_no_caller_starts_on_a_comment(self):
        # Decided 2026-11-14: a reply to `needs-info` waits for a person to re-add
        # `needs-triage` (docs/agents/triage-labels.md), and zizmor needs no ignore for it.
        for name, _, workflow, _ in callers():
            with self.subTest(caller=name):
                code = [line.split("#")[0] for line in workflow.splitlines()]
                self.assertNotIn("issue_comment", "\n".join(code))

    def test_the_only_zizmor_ignores_are_one_per_dangerous_trigger(self):
        # pull_request_target and workflow_run are deliberate; each keeps one ignore of
        # that audit, on its own trigger line, and nothing else is ignored.
        for name, caller, workflow, _ in callers():
            with self.subTest(caller=name):
                ignores = [line for line in workflow.splitlines() if "zizmor:" in line]
                kept = f"  {caller.dangerous_trigger}: # zizmor: ignore[dangerous-triggers]"
                if caller.dangerous_trigger is None:
                    self.assertEqual(ignores, [])
                else:
                    self.assertEqual(len(ignores), 1, ignores)
                    self.assertTrue(ignores[0].startswith(kept), ignores[0])
                    self.assertNotRegex(ignores[0].removeprefix(kept), r"zizmor|\[")


class Token(unittest.TestCase):
    def test_no_scope_by_default(self):
        for name, _, workflow, _ in callers():
            with self.subTest(caller=name):
                self.assertEqual(
                    top_level(workflow, "permissions").strip(), "permissions: {}"
                )

    def test_the_one_job_grants_exactly_its_task_scopes(self):
        # Job-level permissions anywhere else could widen the cap unseen.
        for name, caller, workflow, job in callers():
            with self.subTest(caller=name):
                jobs = top_level(workflow, "jobs")
                self.assertEqual(re.findall(r"(?m)^  (\S+):", jobs), [caller.job])
                self.assertEqual(job_block(job, "permissions"), caller.permissions)
                self.assertEqual(len(re.findall(r"(?m)^\s*permissions:", workflow)), 2)

    def test_the_secret_is_passed_by_name_and_only_where_needed(self):
        # `secrets: inherit` is documented only within an organization (agents ADR-0018).
        expected = {SECRET: f"${{{{ secrets.{SECRET} }}}}"}
        for name, caller, workflow, job in callers():
            with self.subTest(caller=name):
                self.assertNotRegex(workflow, r"secrets:\s*inherit")
                self.assertEqual(
                    job_block(job, "secrets"), expected if caller.takes_secret else {}
                )
                self.assertEqual(
                    re.findall(r"secrets\.(\w+)", workflow),
                    [SECRET] if caller.takes_secret else [],
                )

    def test_no_caller_sets_a_concurrency_group(self):
        # The called workflows hold the only groups; a shared name cancels the caller.
        for name, _, workflow, _ in callers():
            with self.subTest(caller=name):
                self.assertNotIn("concurrency:", workflow)


class Pin(unittest.TestCase):
    def test_each_caller_pins_its_factory_workflow_to_a_commented_commit(self):
        for name, caller, workflow, _ in callers():
            with self.subTest(caller=name):
                self.assertEqual(len(re.findall(r"(?m)^\s*uses:", workflow)), 1)
                pinned = [file for file, _, _ in PIN.findall(workflow)]
                self.assertEqual(pinned, [caller.called])

    def test_all_callers_pin_the_same_commit_and_date(self):
        # One pull request bumps them together (agents docs/agents/factory-onboarding.md),
        # so the comments carry one date too.
        pins = {
            name: PIN.findall(workflow)[0][1:] for name, _, workflow, _ in callers()
        }
        self.assertEqual(len(set(pins.values())), 1, pins)


class PullRequestReview(unittest.TestCase):
    def setUp(self):
        self.inputs = job_block(github_job(read("pr-review.yml"), "pr-review"), "with")

    def test_maintenance_prs_are_left_to_their_own_review(self):
        # Each PR gets one review: maintenance-pr-review.yml takes this prefix only.
        maintenance = read("maintenance-pr-review.yml")
        (prefix,) = re.findall(
            r"startsWith\(github\.head_ref, '([^']+)'\)", maintenance
        )
        self.assertEqual(self.inputs["skip_head_prefixes"], prefix)

    def test_standards_are_an_instruction_file_the_unicode_gate_scans(self):
        standards = ROOT / self.inputs["standards_path"]
        self.assertEqual(standards, ROOT / "instructions/review-standards.md")
        self.assertTrue(standards.is_file())
        self.assertTrue(unicode_gate_scans(standards))

    def test_an_unavailable_review_is_red(self):
        self.assertEqual(self.inputs["fail_on_unavailable"], "true")


# The prek pin of the stub baseline below. The real pin is written once, as PREK= in
# scripts/maintenance-baseline.sh, so a command that runs another pin reads it elsewhere.
STUB_PREK = "9.9.9"


def run_stubbed(
    script: str, *bash_flags: str, baseline_exit: int = 0, uvx_exit: int = 0
) -> tuple[int, list[str]]:
    """Runs SCRIPT as `bash BASH_FLAGS FILE` in a stub repository: its exit code and calls.

    The stub scripts/maintenance-baseline.sh holds PREK=STUB_PREK and exits BASELINE_EXIT,
    the stub uvx exits UVX_EXIT and the stub pipx 0. Each logs one line per call.
    """
    stubs = {
        "repo/scripts/maintenance-baseline.sh": (
            f'PREK={STUB_PREK}\necho baseline >> "$CALLS"\nexit {baseline_exit}'
        ),
        "bin/uvx": f'echo "uvx $*" >> "$CALLS"\nexit {uvx_exit}',
        "bin/pipx": 'echo "pipx $*" >> "$CALLS"',
    }
    with tempfile.TemporaryDirectory() as tmp:
        for path, body in stubs.items():
            stub = Path(tmp, path)
            stub.parent.mkdir(parents=True, exist_ok=True)
            stub.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
            stub.chmod(0o755)
        Path(tmp, "script.sh").write_text(script, encoding="utf-8")
        calls = Path(tmp, "calls")
        calls.touch()
        code = subprocess.run(
            ["bash", "--noprofile", "--norc", *bash_flags, f"{tmp}/script.sh"],
            cwd=Path(tmp, "repo"),
            env={
                **os.environ,
                "CALLS": str(calls),
                "PATH": f"{tmp}/bin{os.pathsep}{os.environ['PATH']}",
            },
            capture_output=True,
            check=False,
        ).returncode
        return code, calls.read_text(encoding="utf-8").splitlines()


class Implementer(unittest.TestCase):
    def setUp(self):
        self.workflow = read("implementer.yml")
        self.inputs = job_block(github_job(self.workflow, "implement"), "with")
        self.gate = read("maintenance-gate.yml")

    def run_gate_hooks(self) -> tuple[int, list[str]]:
        """maintenance-gate's hooks job, its `run:` as GitHub runs it (-eo pipefail)."""
        script = run_script(github_job(self.gate, "hooks"))
        return run_stubbed(script, "-eo", "pipefail")

    def run_check(self, **exits: int) -> tuple[int, list[str]]:
        """The check as the factory runs it: `bash FILE`, without -e."""
        return run_stubbed(self.inputs["check_command"], **exits)

    def run_setup(self) -> tuple[int, list[str]]:
        """The setup as the factory runs it: `bash -e`."""
        return run_stubbed(self.inputs["setup_command"], "-e")

    def test_run_name_names_the_issue(self):
        # The agents claim script and its Fix and Retro tasks find a run by it.
        self.assertIn(
            '\nrun-name: "implementer: issue '
            '#${{ github.event.issue.number || inputs.issue }}"\n',
            self.workflow,
        )

    def test_the_check_runs_the_baseline_then_the_gates_prek_hooks(self):
        # #158 failed CI only on a prek hook the check had not run.
        self.assertTrue(os.access(BASELINE, os.X_OK))
        # The baseline's Bats suite runs from the vendored submodules.
        self.assertEqual(self.inputs["submodules"], "true")
        code, hooks = self.run_gate_hooks()
        self.assertEqual(code, 0)
        self.assertRegex("\n".join(hooks), r"^uvx prek@\S+ run --all-files")
        self.assertEqual(self.run_check(), (0, ["baseline", *hooks]))

    def test_the_check_runs_both_and_is_red_if_either_is(self):
        _, hooks = self.run_gate_hooks()
        for exits in ({"baseline_exit": 1}, {"uvx_exit": 1}):
            with self.subTest(**exits):
                code, calls = self.run_check(**exits)
                self.assertNotEqual(code, 0)
                self.assertEqual(calls, ["baseline", *hooks])

    def test_setup_installs_the_gates_uv_and_prek(self):
        gate_baseline = github_job(self.gate, "baseline")
        (uv,) = re.findall(r"(?m)^ +run: (pipx install uv==\S+)$", gate_baseline)
        _, hooks = self.run_gate_hooks()
        (prek,) = re.findall(r"^uvx (prek@\S+) ", hooks[0])
        self.assertEqual(self.run_setup(), (0, [uv, f"uvx {prek} --version"]))

    def test_the_implementer_cannot_pin_another_prek_than_the_gate(self):
        # All three read the stub's PREK= line; a pin written or read anywhere else
        # would differ from STUB_PREK.
        for name, (code, calls) in {
            "hooks job": self.run_gate_hooks(),
            "check_command": self.run_check(),
            "setup_command": self.run_setup(),
        }.items():
            with self.subTest(command=name):
                self.assertEqual(code, 0)
                pins = re.findall(r"\bprek@(\S+)", "\n".join(calls))
                self.assertEqual(set(pins), {STUB_PREK})
        (pin,) = re.findall(r"(?m)^PREK=(.*)$", BASELINE.read_text(encoding="utf-8"))
        self.assertRegex(pin, r"^\d+\.\d+\.\d+$")


class Rework(unittest.TestCase):
    def setUp(self):
        self.workflow = read("rework.yml")
        self.inputs = job_block(github_job(self.workflow, "rework"), "with")
        self.implementer = job_block(
            github_job(read("implementer.yml"), "implement"), "with"
        )

    def test_it_follows_the_pr_review_by_its_name(self):
        # agents scripts/rework_policy.py takes only a run of .github/workflows/pr-review.yml.
        self.assertEqual(
            workflow_run_sources(self.workflow), [name(read("pr-review.yml"))]
        )
        self.assertEqual(name(self.workflow), "rework")

    def test_the_model_runs_the_implementers_checks(self):
        for key in ("check_command", "setup_command", "submodules"):
            with self.subTest(input=key):
                self.assertEqual(self.inputs[key], self.implementer[key])

    def test_maintenance_prs_get_no_rework_round(self):
        # The called gate serves only the implementer's agent/issue-<n> heads (its
        # default branch_prefix, which implementer.yml keeps), and maintenance PRs,
        # reviewed by maintenance-pr-review.yml, start with another prefix.
        self.assertNotIn("branch_prefix", self.implementer)
        (prefix,) = re.findall(
            r"startsWith\(github\.head_ref, '([^']+)'\)",
            read("maintenance-pr-review.yml"),
        )
        self.assertFalse("agent/issue-".startswith(prefix))


class FixTask(unittest.TestCase):
    # The caller paths agents scripts/factory_failure_policy.py WATCHED_WORKFLOWS names
    # and this repository has; triage-label.yml is not watched.
    WATCHED = ("implementer.yml", "pr-review.yml", "issue-triage.yml", "rework.yml")

    def setUp(self):
        self.workflow = read("fix-task.yml")
        self.sources = workflow_run_sources(self.workflow)

    def test_it_watches_exactly_this_repositorys_watched_callers(self):
        self.assertEqual(self.sources, [name(read(file)) for file in self.WATCHED])
        self.assertEqual(name(self.workflow), "fix-task")

    def test_it_watches_no_other_workflow(self):
        # Not itself, not the unwatched triage label, not the maintenance workflows.
        others = [file.name for file in WORKFLOWS.glob("*.yml")]
        self.assertTrue(set(self.WATCHED) < set(others))
        for file in sorted(set(others) - set(self.WATCHED)):
            with self.subTest(workflow=file):
                self.assertNotIn(name(read(file)), self.sources)

    def test_a_manual_run_plans_only_unless_told_otherwise(self):
        inputs = job_block(github_job(self.workflow, "file"), "with")
        self.assertEqual(inputs["dry_run"], "${{ inputs.dry_run != false }}")
        self.assertRegex(self.workflow, r"(?m)^        default: true$")


if __name__ == "__main__":
    unittest.main()
