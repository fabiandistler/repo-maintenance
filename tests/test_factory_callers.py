"""Guards the callers of the software factory's reusable workflows (#153, #162, #205).

Each caller runs a workflow of fabiandistler/agents in this repository, six of them with
CLAUDE_CODE_OAUTH_TOKEN, so what a later edit could silently widen is checked here: the
events that start a caller, the scopes it grants, the agents commit it pins, how it
passes the secret and that Dependabot bumps the pins together. The inputs that tie the
callers to this repository are checked in tests/test_factory_caller_inputs.py. What the
called workflows do is tested in agents; the first live runs after the merge are the
acceptance.

Run: python3 -m unittest tests/test_factory_callers.py
"""

from __future__ import annotations

import json
import re
import textwrap
import unittest
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from tests.test_gate_template import github_job
from tests.test_review_workflow import top_level

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
DEPENDABOT = ROOT / ".github/dependabot.yml"
FACTORY = "fabiandistler/agents/.github/workflows/"
SECRET = "CLAUDE_CODE_OAUTH_TOKEN"
# Optional; the review and the triage try it first (agents ADR-0036).
API_KEY = "ANTHROPIC_API_KEY"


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
    takes_api_key: bool = False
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
        # actions: write for publish, which dispatches implementer-queue.yml after
        # it sets ready-for-agent (agents ADR-0039).
        {
            "actions": "write",
            "contents": "read",
            "issues": "write",
            "id-token": "write",
        },
        takes_api_key=True,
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
            "id-token": "write",
        },
        dangerous_trigger="pull_request_target",
        takes_api_key=True,
    ),
    "implementer.yml": Caller(
        "factory-implementer.yml",
        "implement",
        {"issues": ["labeled"], "workflow_dispatch": None},
        # issues and pull-requests: read for the model job's pre-check (agents
        # #1523), granted ahead of the pin that needs them.
        {
            "contents": "read",
            "actions": "write",
            "issues": "read",
            "pull-requests": "read",
            "id-token": "write",
        },
    ),
    "implementer-queue.yml": Caller(
        "factory-implementer-queue.yml",
        "start-next",
        {
            "workflow_run": ["completed"],
            "issues": ["closed"],
            "schedule": None,
            "workflow_dispatch": None,
            "push": None,
        },
        {
            "actions": "write",
            # read for a failed implementer run's annotations, to retry a
            # usage-limit failure once (agents ADR-0035).
            "checks": "read",
            "contents": "read",
            "issues": "read",
            "pull-requests": "read",
        },
        takes_secret=False,
        dangerous_trigger="workflow_run",
    ),
    "rework.yml": Caller(
        "factory-rework.yml",
        "rework",
        {"workflow_run": ["completed"], "workflow_dispatch": None},
        {
            "contents": "read",
            # write for the model-free next job, which dispatches rework.yml for a
            # queued review (agents ADR-0031); the gate reads with it.
            "actions": "write",
            "pull-requests": "write",
            "issues": "write",
            "id-token": "write",
        },
        dangerous_trigger="workflow_run",
    ),
    "conflict-merge.yml": Caller(
        "factory-conflict-merge.yml",
        "conflict-merge",
        {"push": None, "workflow_dispatch": None},
        {
            "contents": "read",
            "pull-requests": "write",
            "issues": "write",
            "id-token": "write",
        },
    ),
    "fix-task.yml": Caller(
        "factory-fix-task.yml",
        "file",
        {"workflow_run": ["completed"], "workflow_dispatch": None},
        {"issues": "write", "actions": "read", "checks": "read"},
        takes_secret=False,
        dangerous_trigger="workflow_run",
    ),
    "retro.yml": Caller(
        "factory-retro.yml",
        "retro",
        {"schedule": None, "workflow_dispatch": None},
        {
            "contents": "read",
            "pull-requests": "write",
            "issues": "write",
            "actions": "read",
            "id-token": "write",
        },
    ),
    "pr-issue-links.yml": Caller(
        "factory-pr-issue-links.yml",
        "issue-links",
        {
            "pull_request": [
                "opened",
                "edited",
                "synchronize",
                "reopened",
                "ready_for_review",
            ]
        },
        {"contents": "read", "pull-requests": "read"},
        takes_secret=False,
    ),
    "caller-check.yml": Caller(
        "factory-caller-check.yml",
        "caller-check",
        {"pull_request": None},
        {"contents": "read"},
        takes_secret=False,
    ),
    "hand-part-follow-up.yml": Caller(
        "factory-hand-part-follow-up.yml",
        "file-follow-up",
        {"pull_request": ["closed"]},
        {"contents": "read", "issues": "write"},
        takes_secret=False,
    ),
    "review-retry.yml": Caller(
        "factory-review-retry.yml",
        "review-retry",
        {"workflow_run": ["completed"], "schedule": None, "workflow_dispatch": None},
        # actions: write dispatches pr-review.yml, pull-requests: write posts the
        # retry marker (agents ADR-0029).
        {"actions": "write", "pull-requests": "write"},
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
# with the branch in two words and no date (instructions/review-standards.md, rule 3).
PIN = re.compile(
    rf"(?m)^    uses: {re.escape(FACTORY)}([\w.-]+)@([0-9a-f]{{40}}) # agents main$"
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
        for name, caller, workflow, job in callers():
            names = [SECRET] if caller.takes_secret else []
            names += [API_KEY] if caller.takes_api_key else []
            with self.subTest(caller=name):
                self.assertNotRegex(workflow, r"secrets:\s*inherit")
                self.assertEqual(
                    job_block(job, "secrets"),
                    {key: f"${{{{ secrets.{key} }}}}" for key in names},
                )
                self.assertEqual(re.findall(r"secrets\.(\w+)", workflow), names)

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
        pins = {name: PIN.findall(workflow)[0][1] for name, _, workflow, _ in callers()}
        self.assertEqual(len(set(pins.values())), 1, pins)


def matches(pin: str, patterns: str) -> bool:
    """Whether PIN matches one of PATTERNS, the text of a list such as `["*"]`.

    As in Dependabot, a `*` matches any text, slashes included.
    """
    return any(fnmatchcase(pin, pattern) for pattern in json.loads(patterns))


class Bump(unittest.TestCase):
    """Dependabot bumps all the pins in one pull request (.github/dependabot.yml)."""

    def setUp(self):
        self.config = DEPENDABOT.read_text(encoding="utf-8")
        # Dependabot names a pin by the path before the `@`.
        self.pins = [FACTORY + caller.called for caller in CALLERS.values()]

    def test_the_cooldown_excludes_every_pin(self):
        # agents main moves daily: with the cooldown its newest commit is always too
        # young, and Dependabot never proposes it.
        (excluded,) = re.findall(r"(?m)^      exclude: (\[.*\])$", self.config)
        for pin in self.pins:
            with self.subTest(pin=pin):
                self.assertTrue(matches(pin, excluded))

    def test_every_pin_goes_into_the_agents_group(self):
        # A dependency goes into the first group that matches it: behind the catch-all
        # group, the bumps would silently join the other actions' pull request.
        groups = re.findall(
            r"(?m)^      ([\w-]+):\n        patterns: (\[.*\])$", self.config
        )
        for pin in self.pins:
            with self.subTest(pin=pin):
                matching = [name for name, patterns in groups if matches(pin, patterns)]
                self.assertEqual(matching[:1], ["agents"])


if __name__ == "__main__":
    unittest.main()
