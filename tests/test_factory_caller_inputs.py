"""Checks the inputs that tie the software factory's callers to this repository (#153, #162).

The PR review leaves maintenance PRs to maintenance-pr-review.yml, the implementer's check
and setup run what maintenance-gate runs, the implementer names the queue that starts its
waiting issues (#205), Rework and the Conflict merge run the implementer's checks, the
review retry follows and dispatches the PR review and Fix watches exactly this repository's
factory callers. What every caller must satisfy, its events, scopes, pin and secret, is
guarded in tests/test_factory_callers.py.

Run: python3 -m unittest tests/test_factory_caller_inputs.py
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.test_factory_callers import (
    PIN,
    ROOT,
    WORKFLOWS,
    job_block,
    name,
    read,
    workflow_run_sources,
)
from tests.test_gate_template import github_job
from tests.test_review_workflow import run_script, top_level, unicode_gate_scans

BASELINE = ROOT / "scripts/maintenance-baseline.sh"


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
        for command, (code, calls) in {
            "hooks job": self.run_gate_hooks(),
            "check_command": self.run_check(),
            "setup_command": self.run_setup(),
        }.items():
            with self.subTest(command=command):
                self.assertEqual(code, 0)
                pins = re.findall(r"\bprek@(\S+)", "\n".join(calls))
                self.assertEqual(set(pins), {STUB_PREK})
        (pin,) = re.findall(r"(?m)^PREK=(.*)$", BASELINE.read_text(encoding="utf-8"))
        self.assertRegex(pin, r"^\d+\.\d+\.\d+$")


class ImplementerQueue(unittest.TestCase):
    # The factory implementer's claim keeps `ready-for-agent` on a blocked or
    # at-capacity issue and comments that it waits in the queue. Only a queue caller
    # starts it again: without one, #200 waited with nothing to start it (#205).
    QUEUE = "implementer-queue.yml"

    def setUp(self):
        self.implementer = job_block(
            github_job(read("implementer.yml"), "implement"), "with"
        )

    def queue_inputs(self) -> dict[str, str]:
        return job_block(github_job(read(self.QUEUE), "start-next"), "with")

    def test_the_factory_implementer_comes_with_the_queue_it_names(self):
        called = [file for file, _, _ in PIN.findall(read("implementer.yml"))]
        self.assertEqual(called, ["factory-implementer.yml"])
        self.assertTrue(
            (WORKFLOWS / self.QUEUE).is_file(),
            f"implementer.yml calls the factory implementer, but {self.QUEUE} is missing",
        )
        # The follow-up job dispatches it after a run the queue started, which
        # starts no workflow_run.
        self.assertEqual(self.implementer.get("queue_workflow"), self.QUEUE)
        queue = [file for file, _, _ in PIN.findall(read(self.QUEUE))]
        self.assertEqual(queue, ["factory-implementer-queue.yml"])

    def test_it_follows_and_dispatches_this_repositorys_implementer(self):
        self.assertEqual(
            workflow_run_sources(read(self.QUEUE)), [name(read("implementer.yml"))]
        )
        self.assertEqual(self.queue_inputs()["workflow_file"], "implementer.yml")

    def test_runs_that_start_no_workflow_run_still_reach_the_fix_task(self):
        # Neither a queue-dispatched implementer run nor a queue run the follow-up
        # job dispatched starts workflow_run, so both dispatch fix-task.yml themselves.
        self.assertEqual(name(read("fix-task.yml")), "fix-task")
        self.assertEqual(self.implementer.get("fix_task_workflow"), "fix-task.yml")
        self.assertEqual(self.queue_inputs()["fix_task_workflow"], "fix-task.yml")

    def test_only_a_manual_run_is_dry_and_by_default(self):
        # fix-task.yml's `inputs.dry_run != false` would make every scheduled,
        # workflow_run and issues run here dry, so no waiting issue would start.
        self.assertEqual(
            self.queue_inputs()["dry_run"],
            "${{ github.event_name == 'workflow_dispatch' && inputs.dry_run }}",
        )
        self.assertRegex(read(self.QUEUE), r"(?m)^        default: true$")

    def test_its_merge_or_change_starts_it_once(self):
        # A merge that closes no issue starts no `issues: closed` run, and GitHub
        # may drop the schedule slot, so waiting issues stayed parked (agents #961).
        # A push to main that touches only this file starts it, and dispatches:
        # the dry_run expression is false for push, and start-next skips only a
        # skipped workflow_run.
        (push,) = re.findall(
            r"(?m)^  push:\n((?:    .*\n)*)", top_level(read(self.QUEUE), "on")
        )
        self.assertEqual(
            re.findall(r"(?m)^    (\w+): \[(.*)\]$", push),
            [("branches", "main"), ("paths", f".github/workflows/{self.QUEUE}")],
        )
        guard = github_job(read(self.QUEUE), "start-next")
        self.assertIn("github.event_name != 'workflow_run' ||", guard)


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
        # The called gate serves only agent/<name> heads (agents ADR-0026), and
        # maintenance PRs, reviewed by maintenance-pr-review.yml, start with
        # another prefix.
        self.assertNotIn("branch_prefix", self.implementer)
        (prefix,) = re.findall(
            r"startsWith\(github\.head_ref, '([^']+)'\)",
            read("maintenance-pr-review.yml"),
        )
        self.assertFalse("agent/".startswith(prefix))


class Retro(unittest.TestCase):
    def setUp(self):
        self.workflow = read("retro.yml")
        self.inputs = job_block(github_job(self.workflow, "retro"), "with")
        self.implementer = job_block(
            github_job(read("implementer.yml"), "implement"), "with"
        )

    def test_the_model_runs_the_implementers_checks(self):
        for key in ("check_command", "setup_command", "submodules"):
            with self.subTest(input=key):
                self.assertEqual(self.inputs[key], self.implementer[key])

    def test_it_edits_only_instruction_texts_that_exist(self):
        paths = self.inputs["editable_paths"].split()
        self.assertEqual(paths, ["instructions/", "docs/agents/", "AGENTS.md"])
        for path in paths:
            with self.subTest(path=path):
                self.assertTrue((ROOT / path).exists())
        # The plugin reaches every target repo, and the scanner and the workflows
        # are the gate's own; the factory refuses .github/ and .claude/ itself.
        for path in paths:
            self.assertFalse(path.startswith(("plugins/", "scripts/", ".github/")))

    def test_it_runs_on_a_daily_schedule_off_the_hour_and_off_the_other_crons(self):
        (cron,) = re.findall(r'(?m)^    - cron: "([^"]+)"$', self.workflow)
        minute, _hour, day, month, weekday = cron.split()
        self.assertTrue(minute.isdigit() and minute != "0")
        self.assertEqual((day, month, weekday), ("*", "*", "*"))
        self.assertNotEqual(minute, "17", "the implementer queue runs at :17")

    def test_the_floor_is_this_file(self):
        # agents' gate reads the commit that added this path as the floor.
        self.assertEqual(name(self.workflow), "retro")
        self.assertTrue((WORKFLOWS / "retro.yml").is_file())


def cron_minutes(workflow: str) -> list[str]:
    """The minute field of each `cron:` line of the workflow."""
    return [
        cron.split()[0] for cron in re.findall(r'(?m)^    - cron: "([^"]+)"$', workflow)
    ]


class ConflictMerge(unittest.TestCase):
    def setUp(self):
        self.workflow = read("conflict-merge.yml")
        self.inputs = job_block(github_job(self.workflow, "conflict-merge"), "with")
        self.implementer = job_block(
            github_job(read("implementer.yml"), "implement"), "with"
        )

    def test_the_model_runs_the_implementers_checks(self):
        for key in ("check_command", "setup_command", "submodules"):
            with self.subTest(input=key):
                self.assertEqual(self.inputs[key], self.implementer[key])

    def test_a_push_to_main_plans_and_only_a_manual_run_is_dry(self):
        # The called gate only plans on a push (agents factory-conflict-merge.yml).
        self.assertRegex(
            top_level(self.workflow, "on"), r"(?m)^  push:\n    branches: \[main\]$"
        )
        self.assertEqual(
            self.inputs["dry_run"],
            "${{ github.event_name == 'workflow_dispatch' && inputs.dry_run }}",
        )
        self.assertRegex(self.workflow, r"(?m)^        default: true$")


class ReviewRetry(unittest.TestCase):
    # agents scripts/review_retry.py dispatches pr-review.yml with `pr` and `dry_run`
    # (ADR-0029); a review it dispatched itself starts no workflow_run (agents #858).
    def setUp(self):
        self.workflow = read("review-retry.yml")
        self.inputs = job_block(github_job(self.workflow, "review-retry"), "with")

    def test_it_follows_the_pr_review_by_its_name(self):
        self.assertEqual(
            workflow_run_sources(self.workflow), [name(read("pr-review.yml"))]
        )
        self.assertEqual(name(self.workflow), "review-retry")

    def test_the_pr_review_it_dispatches_takes_pr_and_dry_run(self):
        (dispatch,) = re.findall(
            r"(?m)^  workflow_dispatch:\n((?:    .*\n)*)",
            top_level(read("pr-review.yml"), "on"),
        )
        inputs = re.findall(r"(?m)^      (\w+):$", dispatch)
        self.assertEqual(inputs, ["pr", "dry_run"])

    def test_only_a_manual_run_is_dry_and_by_default(self):
        # `inputs.dry_run != false` would make every workflow_run and scheduled sweep
        # dry, so no review would be re-run.
        self.assertEqual(
            self.inputs["dry_run"],
            "${{ github.event_name == 'workflow_dispatch' && inputs.dry_run }}",
        )
        self.assertRegex(self.workflow, r"(?m)^        default: true$")

    def test_it_runs_hourly_off_the_hour_and_off_the_other_crons(self):
        (cron,) = re.findall(r'(?m)^    - cron: "([^"]+)"$', self.workflow)
        minute, *rest = cron.split()
        self.assertTrue(minute.isdigit() and minute != "0")
        self.assertEqual(rest, ["*", "*", "*", "*"])
        others = [
            other
            for file in sorted(WORKFLOWS.glob("*.yml"))
            if file.name != "review-retry.yml"
            for other in cron_minutes(file.read_text(encoding="utf-8"))
        ]
        self.assertIn("17", others, "the implementer queue runs at :17")
        self.assertNotIn(minute, others)


class PrIssueLinks(unittest.TestCase):
    def test_bot_written_prs_are_skipped(self):
        job = github_job(read("pr-issue-links.yml"), "issue-links")
        self.assertIn("github.event.pull_request.user.login != 'dependabot[bot]'", job)
        (prefix,) = re.findall(
            r"startsWith\(github\.head_ref, '([^']+)'\)",
            read("maintenance-pr-review.yml"),
        )
        self.assertIn(f"!startsWith(github.head_ref, '{prefix}')", job)


class FixTask(unittest.TestCase):
    # The caller paths agents scripts/factory_failure_policy.py WATCHED_WORKFLOWS names
    # and this repository has; triage-label.yml is not watched.
    WATCHED = (
        "implementer.yml",
        "pr-review.yml",
        "issue-triage.yml",
        "rework.yml",
        "retro.yml",
        "implementer-queue.yml",
        "review-retry.yml",
        "conflict-merge.yml",
    )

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
