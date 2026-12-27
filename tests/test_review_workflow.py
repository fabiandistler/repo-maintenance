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
    tracked = subprocess.run(  # nosec B603 B607
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    return gate.is_instruction_file(
        path.relative_to(ROOT).as_posix(), gate.skill_folders(tracked)
    )


def top_level(workflow: str, key: str) -> str:
    """The top-level block KEY: from its line up to the next top-level key."""
    match = re.search(
        rf"^{re.escape(key)}:.*?(?=^\S|\Z)", workflow, flags=re.MULTILINE | re.DOTALL
    )
    if match is None:
        raise AssertionError(f"no top-level {key}: in the workflow")
    return match.group(0)


def job_steps(workflow: str, job: str) -> list[str]:
    """Each step of JOB: from its `- ` line up to the next step or the end."""
    return re.findall(
        r"^      - .*?(?=^      - |\Z)",
        github_job(workflow, job),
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
        self.steps = job_steps(self.workflow, "review")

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

    def test_shared_conventions_use_the_factory_review_pin(self):
        step = step_named(self.steps, "Fetch shared review conventions")
        caller = ROOT / ".github/workflows/pr-review.yml"
        (agents_sha,) = re.findall(
            r"factory-pr-review\.yml@([0-9a-f]{40})", caller.read_text(encoding="utf-8")
        )
        expected_path = "review-criteria/code-review-conventions.md"
        self.assertIn(expected_path, self.review_step())
        with tempfile.TemporaryDirectory() as worktree_dir:
            worktree = Path(worktree_dir)
            workflows = worktree / ".github/workflows"
            workflows.mkdir(parents=True)
            (workflows / caller.name).write_bytes(caller.read_bytes())
            gh = worktree / "gh"
            gh.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\n", encoding="utf-8")
            gh.chmod(0o755)
            subprocess.run(
                ["bash", "-eo", "pipefail", "-c", run_script(step)],
                env={
                    **os.environ,
                    "PATH": f"{worktree}{os.pathsep}{os.environ['PATH']}",
                },
                cwd=worktree,
                check=True,
            )
            requested = (
                (worktree / expected_path).read_text(encoding="utf-8").splitlines()
            )
        self.assertEqual(
            requested,
            [
                "api",
                "-H",
                "Accept: application/vnd.github.raw+json",
                (
                    "repos/fabiandistler/agents/contents/instructions/on-demand/"
                    f"70-code-review-conventions.md?ref={agents_sha}"
                ),
            ],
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

# Stand-ins for the two secrets the job holds.
TOKENS = {
    "GH_TOKEN": "ghs_" + "x" * 36,
    "CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-oat01-" + "y" * 40,
}


class JobTail(WorkflowCase):
    """Runs the job's last steps as GitHub does (bash -eo pipefail) with a stub gh.

    The posting step runs unless a step before it failed; the failed-run step runs when
    the job has failed and the posting step set no FAIL verdict, as its `if:` says.
    """

    FAILED_RUN_IF = "failure() && steps.post.outputs.verdict != 'FAIL'"

    def run_tail(
        self,
        outcome: str,
        result: dict | str,
        *,
        earlier_step_failed: bool = False,
        gh_exit: int = 0,
    ) -> tuple[bool, str, str | None]:
        """Whether the job is red, the steps' stdout, and the posted comment (or None)."""
        post, failed_run = self.steps[-2], self.steps[-1]
        red, out, comment = earlier_step_failed, "", None
        with tempfile.TemporaryDirectory() as tmp:
            posted = Path(tmp, "posted.md")
            outputs = Path(tmp, "outputs")
            outputs.touch()
            gh = Path(tmp, "bin", "gh")
            gh.parent.mkdir()
            gh.write_text(
                "#!/bin/sh\n"
                '[ "$1 $2" = "pr comment" ] || exit 9\n'
                f"[ {gh_exit} = 0 ] || exit {gh_exit}\n"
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
                "GITHUB_OUTPUT": str(outputs),
                "GITHUB_REPOSITORY": "owner/repo",
                "PR": "7",
                "OUTCOME": outcome,
                "RESULT": result if isinstance(result, str) else json.dumps(result),
                **TOKENS,
            }

            def run(step: str) -> int:
                nonlocal out
                done = subprocess.run(
                    [
                        "bash",
                        "--noprofile",
                        "--norc",
                        "-eo",
                        "pipefail",
                        "-c",
                        run_script(step),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                out += done.stdout
                return done.returncode

            if not earlier_step_failed:
                red = run(post) != 0
            verdict = dict(
                line.split("=", 1)
                for line in outputs.read_text(encoding="utf-8").splitlines()
            ).get("verdict")
            if red and verdict != "FAIL":
                run(failed_run)
            if posted.exists():
                comment = posted.read_text(encoding="utf-8")
        return red, out, comment

    def test_the_last_two_steps_post_and_report_a_failed_run(self):
        post, failed_run = self.steps[-2], self.steps[-1]
        self.assertRegex(post, r"(?m)^ +id: post$")
        self.assertNotRegex(
            post, r"(?m)^ +if:", "the posting step runs only when all did"
        )
        self.assertRegex(failed_run, rf"(?m)^ +if: {re.escape(self.FAILED_RUN_IF)}$")

    def test_only_the_review_step_continues_on_error(self):
        # A step that continues on error would fail without failure() seeing it.
        for step in self.steps:
            with self.subTest(step=step.splitlines()[0]):
                if "continue-on-error: true" in step:
                    self.assertEqual(step, self.review_step())

    def test_pass_posts_one_comment_starting_with_pass_and_stays_green(self):
        red, _, comment = self.run_tail("success", PASS_RESULT)
        self.assertFalse(red)
        self.assertRegex(comment or "", r"\APASS")

    def test_fail_posts_a_comment_starting_with_fail_and_turns_red(self):
        red, out, comment = self.run_tail("success", FAIL_RESULT)
        self.assertTrue(red)
        self.assertRegex(comment or "", r"\AFAIL")
        self.assertIn("title=Review verdict: FAIL", out)
        self.assertNotIn("Review run failed", out)

    def test_each_finding_names_its_file_and_line(self):
        _, _, comment = self.run_tail("success", FAIL_RESULT)
        self.assertIn("`scripts/x.sh:12`", comment or "")
        self.assertIn("`pr.json`", comment or "")

    def assert_failed_run(self, red: bool, out: str, comment: str | None) -> None:
        self.assertTrue(red)
        self.assertIsNone(comment)
        self.assertIn("title=Review run failed", out)
        self.assertNotIn("Review verdict", out)

    def test_a_failed_review_run_is_red_without_a_verdict_comment(self):
        self.assert_failed_run(*self.run_tail("failure", ""))

    def test_a_result_without_a_verdict_counts_as_a_failed_run(self):
        for result in ("", " \n", "{}", '{"verdict": "MAYBE"}', "not json"):
            with self.subTest(result=result):
                self.assert_failed_run(*self.run_tail("success", result))

    def test_a_failed_step_before_the_review_counts_as_a_failed_run(self):
        # Checkout or fetching the PR failed: the posting step is skipped.
        self.assert_failed_run(*self.run_tail("skipped", "", earlier_step_failed=True))

    def test_the_posting_step_holds_both_token_values_to_check_against(self):
        post = step_named(self.steps, "Post the verdict")
        self.assertRegex(post, r"(?m)^ +GH_TOKEN: \$\{\{ github\.token \}\}$")
        self.assertRegex(
            post,
            r"(?m)^ +CLAUDE_CODE_OAUTH_TOKEN: "
            r"\$\{\{ secrets\.CLAUDE_CODE_OAUTH_TOKEN \}\}$",
        )

    def test_a_comment_holding_a_token_value_is_not_posted(self):
        # A prompt injection could get a token into the model's text; the comment is public.
        for name, value in TOKENS.items():
            for result in (PASS_RESULT, FAIL_RESULT):
                leak = {**result, "summary": f"The environment holds {value}."}
                with self.subTest(token=name, verdict=result["verdict"]):
                    red, out, comment = self.run_tail("success", leak)
                    self.assert_failed_run(red, out, comment)
                    self.assertNotIn(value, out)

    def test_a_comment_that_cannot_be_posted_counts_as_a_failed_run(self):
        for result in (PASS_RESULT, FAIL_RESULT):
            with self.subTest(verdict=result["verdict"]):
                self.assert_failed_run(*self.run_tail("success", result, gh_exit=1))


if __name__ == "__main__":
    unittest.main()
