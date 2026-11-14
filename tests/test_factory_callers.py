"""Guards the four callers of the software factory's reusable workflows (#153).

Each caller runs a workflow of fabiandistler/agents in this repository, three of them with
CLAUDE_CODE_OAUTH_TOKEN, so what a later edit could silently widen is checked here: the
events that start a caller, the scopes it grants, the agents commit it pins and how it
passes the secret. Also checked: the inputs that tie the callers to this repository, such
as the PR review leaving maintenance PRs to maintenance-pr-review.yml. What the called
workflows do is tested in agents; the first live runs after the merge are the acceptance.

Run: python3 -m unittest tests/test_factory_callers.py
"""

from __future__ import annotations

import os
import re
import unittest
from dataclasses import dataclass
from pathlib import Path

from tests.test_gate_template import github_job
from tests.test_review_workflow import top_level, unicode_gate_scans

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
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
    ),
    "implementer.yml": Caller(
        "factory-implementer.yml",
        "implement",
        {"issues": ["labeled"], "workflow_dispatch": None},
        {"contents": "read", "actions": "read", "id-token": "write"},
    ),
}


def read(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def job_block(job: str, block: str) -> dict[str, str]:
    """The `key: value` lines under BLOCK (with, secrets, permissions) of a JOB text."""
    match = re.search(rf"(?m)^    {block}:\n((?:      .*\n)*)", job)
    if match is None:
        return {}
    entries = {}
    for line in match.group(1).splitlines():
        entry = re.match(r"^      ([\w-]+): (.+)$", line)
        if entry:
            entries[entry.group(1)] = entry.group(2)
    return entries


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
    r" # agents main, \d{4}-\d{2}-\d{2}$"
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

    def test_the_only_zizmor_ignore_is_on_the_pr_reviews_trigger(self):
        kept = "pull_request_target: # zizmor: ignore[dangerous-triggers]"
        ignores = [
            (name, line.strip())
            for name, _, workflow, _ in callers()
            for line in workflow.splitlines()
            if "zizmor:" in line
        ]
        self.assertEqual(ignores, [("pr-review.yml", kept)])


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
                pinned = [file for file, _ in PIN.findall(workflow)]
                self.assertEqual(pinned, [caller.called])

    def test_all_callers_pin_the_same_commit(self):
        # One pull request bumps them together (agents docs/agents/factory-onboarding.md).
        shas = {name: PIN.findall(workflow)[0][1] for name, _, workflow, _ in callers()}
        self.assertEqual(len(set(shas.values())), 1, shas)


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


class Implementer(unittest.TestCase):
    def setUp(self):
        self.workflow = read("implementer.yml")
        self.inputs = job_block(github_job(self.workflow, "implement"), "with")

    def test_run_name_names_the_issue(self):
        # The agents claim script and its Fix and Retro tasks find a run by it.
        self.assertIn(
            '\nrun-name: "implementer: issue '
            '#${{ github.event.issue.number || inputs.issue }}"\n',
            self.workflow,
        )

    def test_the_check_is_the_baseline(self):
        check = ROOT / self.inputs["check_command"]
        self.assertEqual(check, ROOT / "scripts/maintenance-baseline.sh")
        self.assertTrue(os.access(check, os.X_OK))
        # The baseline's Bats suite runs from the vendored submodules.
        self.assertEqual(self.inputs["submodules"], "true")

    def test_setup_installs_the_uv_the_gate_installs(self):
        gate = github_job(read("maintenance-gate.yml"), "baseline")
        (gate_uv,) = re.findall(r"(?m)^ +run: (pipx install uv==\S+)$", gate)
        self.assertEqual(self.inputs["setup_command"], gate_uv)


if __name__ == "__main__":
    unittest.main()
