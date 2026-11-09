"""Guards the automated review of maintenance PRs (#133, #135, #136).

The workflow runs a model with a secret on code a maintenance run wrote, so what a later
edit could silently widen is checked here: which events start it, which branches it
reviews, what its token may do, and where its instructions come from. The prompt's wording
and the model's judgment are not tested; the first live maintenance PR is the acceptance.

Run: python3 -m unittest tests/test_review_workflow.py
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from tests.test_gate_template import github_job

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/maintenance-pr-review.yml"
PROMPT = ROOT / "instructions/maintenance-pr-review.md"
STANDARDS = ROOT / "instructions/review-standards.md"
UNICODE_GATE = (
    ROOT / "plugins/repo-maintenance/assets/maintenance-instruction-unicode.py"
)


def unicode_gate_scans(path: Path) -> bool:
    """Whether the instruction-unicode gate checks PATH without an --include."""
    spec = importlib.util.spec_from_file_location("instruction_unicode", UNICODE_GATE)
    assert spec is not None and spec.loader is not None
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    return gate.is_instruction_file(path.relative_to(ROOT).as_posix())


def top_level(workflow: str, key: str) -> str:
    """The top-level block KEY: from its line up to the next top-level key."""
    match = re.search(
        rf"^{re.escape(key)}:.*?(?=^\S|\Z)", workflow, flags=re.MULTILINE | re.DOTALL
    )
    if match is None:
        raise AssertionError(f"no top-level {key}: in {WORKFLOW.name}")
    return match.group(0)


def review_steps(workflow: str) -> list[str]:
    """Each step of the review job: from its `- ` line up to the next step or the end."""
    return re.findall(
        r"^      - .*?(?=^      - |\Z)",
        github_job(workflow, "review"),
        flags=re.MULTILINE | re.DOTALL,
    )


def steps_using(steps: list[str], action: str) -> list[str]:
    """The steps that use ACTION."""
    return [
        step for step in steps if re.match(rf" +- uses: {re.escape(action)}@", step)
    ]


def step_named(steps: list[str], name: str) -> str:
    """The one step called NAME."""
    named = [
        step
        for step in steps
        if re.search(rf"(?m)^ +(?:- )?name: {re.escape(name)}$", step)
    ]
    if len(named) != 1:
        raise AssertionError(f"{len(named)} steps named {name!r}, expected one")
    return named[0]


def run_script(step: str) -> str:
    """The block `run: |` of STEP, dedented; empty if the step has none."""
    match = re.search(r"(?m)^( +)run: \|\n((?:\1  .*\n|\n)*)", step)
    return textwrap.dedent(match.group(2)) if match else ""


def claude_args(step: str) -> dict[str, list[str]]:
    """The flags in the `claude_args: |` block of STEP and their values.

    Read as claude-code-action reads them: a flag takes every value up to the next flag,
    and a value is split at commas.
    """
    match = re.search(r"(?m)^( +)claude_args: \|\n((?:\1  .*\n)*)", step)
    if match is None:
        raise AssertionError("no claude_args: | block")
    flags: dict[str, list[str]] = {}
    current: list[str] = []
    for word in shlex.split(match.group(2)):
        if word.startswith("--"):
            current = flags.setdefault(word, [])
        else:
            current.extend(word.split(","))
    return flags


class WorkflowCase(unittest.TestCase):
    def setUp(self):
        self.workflow = WORKFLOW.read_text(encoding="utf-8")
        self.steps = review_steps(self.workflow)

    def review_step(self) -> str:
        """The one claude-code-action step: the model's run."""
        (review,) = steps_using(self.steps, "anthropics/claude-code-action")
        return review


class Trigger(WorkflowCase):
    def test_only_event_is_pull_request_opened(self):
        on = top_level(self.workflow, "on")
        self.assertEqual(
            on.strip().splitlines(),
            ["on:", "  pull_request:", "    types: [opened]"],
        )

    def test_pull_request_target_is_absent(self):
        self.assertNotIn("pull_request_target", self.workflow)

    def test_the_only_job_runs_only_for_maintenance_branches_of_this_repository(self):
        jobs = top_level(self.workflow, "jobs")
        self.assertEqual(re.findall(r"(?m)^  (\S+):", jobs), ["review"])
        (condition,) = re.findall(r"(?m)^    if: (.+)$", jobs)
        self.assertIn("startsWith(github.head_ref, 'maintenance/')", condition)
        # Same-repository: a fork's branch may be called maintenance/ too.
        self.assertIn(
            "github.event.pull_request.head.repo.full_name == github.repository",
            condition,
        )
        self.assertNotRegex(condition, r"\|\|", "an || would widen the restriction")


class InstructionSource(WorkflowCase):
    """A PR must not rewrite the rules it is reviewed by."""

    def test_every_checkout_is_the_default_branch_without_credentials(self):
        checkouts = steps_using(self.steps, "actions/checkout")
        self.assertTrue(checkouts, "no actions/checkout step")
        for step in checkouts:
            with self.subTest(step=step):
                self.assertRegex(
                    step,
                    r"(?m)^ +ref: \$\{\{ github\.event\.repository\.default_branch \}\}$",
                )
                self.assertRegex(step, r"(?m)^ +persist-credentials: false$")

    def test_no_step_checks_out_or_fetches_the_pr_head(self):
        # The PR arrives as diff and metadata only; its files never reach the workspace.
        for step in self.steps:
            with self.subTest(step=step.splitlines()[0]):
                self.assertNotRegex(
                    step,
                    r"\bgh (?:pr checkout|repo clone)\b"
                    r"|\bgit\s+(?:fetch|checkout|switch|pull|clone|worktree|restore)\b"
                    r"|refs/pull/|pull_request\.head\.(?:sha|ref)",
                )

    def test_prompt_and_standards_are_instruction_files_from_the_checkout(self):
        for instruction_file in (PROMPT, STANDARDS):
            with self.subTest(instruction_file=instruction_file.name):
                self.assertIn(
                    f"{instruction_file.relative_to(ROOT)}", self.review_step()
                )
                self.assertTrue(instruction_file.is_file())

    def test_prompt_and_standards_lie_where_the_instruction_unicode_gate_scans(self):
        for instruction_file in (PROMPT, STANDARDS):
            with self.subTest(instruction_file=instruction_file.name):
                self.assertTrue(unicode_gate_scans(instruction_file))


class Token(WorkflowCase):
    def test_permissions_are_exactly_contents_read_and_pull_requests_write(self):
        permissions = top_level(self.workflow, "permissions")
        granted = [
            line
            for line in permissions.strip().splitlines()[1:]
            if not line.strip().startswith("#")
        ]
        self.assertEqual(
            sorted(granted), ["  contents: read", "  pull-requests: write"]
        )

    def test_no_job_sets_its_own_permissions(self):
        # Job-level permissions replace the top-level ones and could widen them unseen.
        self.assertEqual(self.workflow.count("permissions:"), 1)

    def test_the_model_only_gets_read_tools(self):
        # With Bash it could call gh with this job's pull-requests: write token.
        review = self.review_step()
        denied = claude_args(review)["--disallowedTools"]
        self.assertTrue({"Bash", "Edit", "Write"} <= set(denied))
        self.assertNotRegex(review, r"--(?:allowed-tools|mcp-config|dangerously)")

    def test_the_model_reads_only_inside_the_workspace(self):
        # /proc/self/environ holds both tokens. dontAsk denies every call no rule
        # pre-approves, and a read outside the working directory needs approval, so
        # only reads under ./ may be pre-approved: a bare Read, Glob or Grep would
        # approve them everywhere.
        args = claude_args(self.review_step())
        self.assertEqual(args.get("--permission-mode"), ["dontAsk"])
        for rule in args.get("--allowedTools", []):
            with self.subTest(rule=rule):
                self.assertRegex(rule, r"^Read\(\./[^)]*\)$")

    def test_the_model_cannot_read_the_git_config_or_proc(self):
        # claude-code-action writes github_token into the origin URL in .git/config,
        # inside the workspace. A deny rule outranks any allow rule a later edit adds.
        denied = claude_args(self.review_step())["--disallowedTools"]
        self.assertIn("Read(./.git/**)", denied)
        self.assertIn("Read(//proc/**)", denied)

    def test_one_run_per_pull_request_at_a_time(self):
        concurrency = top_level(self.workflow, "concurrency")
        self.assertIn("github.event.pull_request.number", concurrency)
        self.assertRegex(concurrency, r"(?m)^  cancel-in-progress: false$")


class Pinning(unittest.TestCase):
    def test_every_action_is_pinned_to_a_commit_sha_with_its_version(self):
        uses = re.findall(
            r"(?m)^ +(?:- )?uses: (.+)$", WORKFLOW.read_text(encoding="utf-8")
        )
        self.assertTrue(uses)
        for ref in uses:
            with self.subTest(ref=ref):
                self.assertRegex(
                    ref, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$"
                )


PASS_RESULT = {
    "verdict": "PASS",
    "job": "doc-drift",
    "summary": "Fixes two stale argument names in the README.",
    "findings": [],
}
FAIL_RESULT = {
    "verdict": "FAIL",
    "job": "doc-drift",
    "summary": "Changes a default value.",
    "findings": [
        {
            "file": "scripts/x.sh",
            "line": 12,
            "finding": "Default changed: behavior change.",
        },
        {
            "file": "pr.json",
            "line": 0,
            "finding": "412 lines, over the 300-line budget.",
        },
    ],
}


class VerdictStep(unittest.TestCase):
    """Runs the posting step as GitHub does (bash -eo pipefail) with a stub gh."""

    def post(self, outcome: str, result: dict | str) -> tuple[int, str, str | None]:
        """Exit code, stdout, and the posted comment (None if nothing was posted)."""
        steps = review_steps(WORKFLOW.read_text(encoding="utf-8"))
        script = run_script(step_named(steps, "Post the verdict"))
        with tempfile.TemporaryDirectory() as tmp:
            posted = Path(tmp, "posted.md")
            gh = Path(tmp, "bin", "gh")
            gh.parent.mkdir()
            gh.write_text(
                "#!/bin/sh\n"
                '[ "$1 $2" = "pr comment" ] || exit 9\n'
                'while [ "$#" -gt 0 ]; do\n'
                f'  [ "$1" = --body-file ] && cat "$2" >> "{posted}"\n'
                "  shift\n"
                "done\n",
                encoding="utf-8",
            )
            gh.chmod(0o755)
            env = {
                **os.environ,
                "PATH": f"{gh.parent}{os.pathsep}{os.environ['PATH']}",
                "RUNNER_TEMP": tmp,
                "GITHUB_REPOSITORY": "owner/repo",
                "PR": "7",
                "OUTCOME": outcome,
                "RESULT": result if isinstance(result, str) else json.dumps(result),
            }
            done = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            comment = posted.read_text(encoding="utf-8") if posted.exists() else None
            return done.returncode, done.stdout, comment

    def test_pass_posts_one_comment_starting_with_pass_and_stays_green(self):
        code, _, comment = self.post("success", PASS_RESULT)
        self.assertEqual(code, 0)
        self.assertRegex(comment or "", r"\APASS")

    def test_fail_posts_a_comment_starting_with_fail_and_turns_red(self):
        code, out, comment = self.post("success", FAIL_RESULT)
        self.assertNotEqual(code, 0)
        self.assertRegex(comment or "", r"\AFAIL")
        self.assertIn("title=Review verdict: FAIL", out)

    def test_each_finding_names_its_file_and_line(self):
        _, _, comment = self.post("success", FAIL_RESULT)
        self.assertIn("`scripts/x.sh:12`", comment or "")
        self.assertIn("`pr.json`", comment or "")

    def test_a_failed_review_run_is_red_without_a_verdict_comment(self):
        code, out, comment = self.post("failure", "")
        self.assertNotEqual(code, 0)
        self.assertIsNone(comment)
        self.assertIn("title=Review run failed", out)
        self.assertNotIn("Review verdict", out)

    def test_a_result_without_a_verdict_counts_as_a_failed_run(self):
        for result in ("", "{}", '{"verdict": "MAYBE"}', "not json"):
            with self.subTest(result=result):
                code, out, comment = self.post("success", result)
                self.assertNotEqual(code, 0)
                self.assertIsNone(comment)
                self.assertIn("title=Review run failed", out)


if __name__ == "__main__":
    unittest.main()
