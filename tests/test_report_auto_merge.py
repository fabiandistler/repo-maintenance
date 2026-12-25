"""Guards the workflow that merges a maintenance PR which only adds a report.

It merges into main without a human, so what a later edit could silently widen is checked
here: which pull requests start it and whose copy of the file then runs, what its token may
do, which changed files count as a report, what it waits for, and that the branch goes only
after the merge. The job's steps run with a stub gh and the real jq. What GitHub itself
refuses to merge is not tested; the first live report PR is the acceptance.

Run: python3 -m unittest tests/test_report_auto_merge.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import NamedTuple

from tests.test_factory_callers import job_block
from tests.test_gate_template import github_job
from tests.test_review_workflow import job_steps, run_script, top_level

WORKFLOW = (
    Path(__file__).resolve().parents[1] / ".github/workflows/report-auto-merge.yml"
)
JOB = "report-auto-merge"
# On the steps that wait and merge; run_job skips them as GitHub does.
REPORT_ONLY_IF = "if: steps.scope.outputs.report_only == 'true'"

HEAD = "c0ffee" + "0" * 34
BRANCH = "maintenance/deps-audit-2026-12-24"
# What GitHub fills into the job's `env:`. Any other expression there fails every test that
# runs the job. Above all a secret: the ruleset on main binds the workflow's token, but not
# one of the maintainer's.
CONTEXT = {
    "${{ github.token }}": "workflow-token",
    "${{ github.event.pull_request.number }}": "7",
    "${{ github.head_ref }}": BRANCH,
    "${{ github.event.pull_request.head.sha }}": HEAD,
}

FILES = "gh api repos/owner/repo/pulls/7/files"
CHECKS = f"gh api --paginate repos/owner/repo/commits/{HEAD}/check-runs?per_page=100"
MERGE = (
    f"gh api -X PUT repos/owner/repo/pulls/7/merge -f merge_method=merge -f sha={HEAD}"
)
DELETE = f"gh api -X DELETE repos/owner/repo/git/refs/heads/{BRANCH}"

# Logs the call and answers it with the next line of `answers`, through the call's --jq
# filter if it has one. With no answer left it fails, as gh does on an HTTP error.
STUB_GH = """#!/bin/sh
call=gh
while [ "$#" -gt 0 ] && [ "$1" != --jq ]; do
  call="$call $1"
  shift
done
echo "$call" >> "$STUB/calls"
read -r answer < "$STUB/answers" || exit 1
tail -n +2 "$STUB/answers" > "$STUB/rest" && mv "$STUB/rest" "$STUB/answers"
printf '%s\\n' "$answer" | jq -r "${2:-.}"
"""
STUB_SLEEP = '#!/bin/sh\necho "sleep $*" >> "$STUB/calls"\n'


def added(filename: str) -> dict[str, str]:
    """A file of a pull request, as the API lists it."""
    return {"status": "added", "filename": filename}


REPORT = added("maintenance/reports/2026-12-24-deps-audit.md")
RUN_RECORD = added("maintenance/runs/2026-12-24-deps-audit.md")


def check_runs(**conclusions: str | None) -> dict[str, list]:
    """The checks on the head, as the API lists them; None is a check still running.

    This job's own check is always among them.
    """
    return {
        "check_runs": [
            {"name": name, "conclusion": conclusion}
            for name, conclusion in {JOB: None, **conclusions}.items()
        ]
    }


# The factory's review skips maintenance PRs, but its checks stand next to `review`.
FACTORY_REVIEW = {"pr-review / assess": "success", "pr-review / review": "skipped"}
GREEN = check_runs(review="success", baseline="success", **FACTORY_REVIEW)
MERGED = {"message": "Pull Request successfully merged"}
DELETED = ""


class Job(NamedTuple):
    red: bool
    log: str
    # Each call of gh, without its --jq filter, and of sleep.
    calls: list[str]


class JobCase(unittest.TestCase):
    def setUp(self):
        self.workflow = WORKFLOW.read_text(encoding="utf-8")
        self.job = github_job(self.workflow, JOB)

    def run_job(self, *answers: object) -> Job:
        """Runs the job's steps as GitHub does (bash -e); gh gives ANSWERS in turn."""
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp)
            for name, script in (("gh", STUB_GH), ("sleep", STUB_SLEEP)):
                (stub / name).write_text(script, encoding="utf-8")
                (stub / name).chmod(0o755)
            lines = "".join(json.dumps(answer) + "\n" for answer in answers)
            (stub / "answers").write_text(lines, encoding="utf-8")
            output = stub / "output"
            output.touch()
            env = {
                **os.environ,
                "PATH": f"{stub}{os.pathsep}{os.environ['PATH']}",
                "STUB": tmp,
                "GITHUB_OUTPUT": str(output),
                "GITHUB_JOB": JOB,
                "GITHUB_REPOSITORY": "owner/repo",
            }
            for name, expression in job_block(self.job, "env").items():
                env[name] = CONTEXT[expression]
            red, log = False, ""
            for step in job_steps(self.workflow, JOB):
                report_only = "report_only=true" in output.read_text(encoding="utf-8")
                if REPORT_ONLY_IF in step and not report_only:
                    continue
                done = subprocess.run(
                    ["bash", "-e", "-c", run_script(step)],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                log += done.stdout
                red = done.returncode != 0
                if red:
                    break
            calls = (stub / "calls").read_text(encoding="utf-8").splitlines()
        return Job(red, log, calls)


class Trigger(JobCase):
    def test_it_runs_mains_copy_and_only_when_a_pull_request_to_main_opens(self):
        # On pull_request GitHub would run the pull request's own copy of this file, which
        # could drop every rule below. Only `opened`: a later push gets no review.
        self.assertEqual(
            top_level(self.workflow, "on").strip().splitlines(),
            [
                "on:",
                "  pull_request_target: # zizmor: ignore[dangerous-triggers]",
                "    types: [opened]",
                "    branches: [main]",
            ],
        )

    def test_only_maintenance_branches_of_this_repository_and_no_draft(self):
        (condition,) = re.findall(r"(?m)^    if: >-\n((?:      .*\n)+)", self.job)
        self.assertEqual(
            " ".join(condition.split()).split(" && "),
            [
                "startsWith(github.head_ref, 'maintenance/')",
                "github.event.pull_request.head.repo.full_name == github.repository",
                "github.event.pull_request.draft == false",
            ],
        )


class Token(JobCase):
    def test_the_one_job_has_exactly_the_scopes_of_a_merge(self):
        jobs = top_level(self.workflow, "jobs")
        self.assertEqual(re.findall(r"(?m)^  (\S+):", jobs), [JOB])
        self.assertEqual(
            top_level(self.workflow, "permissions").strip(), "permissions: {}"
        )
        self.assertEqual(
            job_block(self.job, "permissions"),
            {"contents": "write", "pull-requests": "write", "checks": "read"},
        )

    def test_no_action_and_no_checkout_gets_the_token_that_can_push(self):
        self.assertNotRegex(self.workflow, r"(?m)^ +(?:- )?uses:|\bgit ")


class Scope(JobCase):
    def test_a_new_report_with_its_run_record_merges_at_the_checked_head(self):
        # GitHub keeps the branch after a merge with this token, so the job deletes it.
        job = self.run_job([REPORT, RUN_RECORD], GREEN, MERGED, DELETED)
        self.assertFalse(job.red)
        self.assertEqual(job.calls, [FILES, CHECKS, MERGE, DELETE])
        # run_job does not look at the id, but without it GitHub never merges anything.
        self.assertIn("        id: scope\n", self.job)

    def test_every_other_pull_request_waits_for_the_maintainer(self):
        others = {
            "an earlier report changed": [RUN_RECORD, REPORT | {"status": "modified"}],
            "a report removed": [RUN_RECORD, REPORT | {"status": "removed"}],
            "a report renamed": [RUN_RECORD, REPORT | {"status": "renamed"}],
            "a report without its run record": [REPORT],
            # A run record postpones its job by a cooldown.
            "a run record without its report": [RUN_RECORD],
            "no file": [],
        }
        for name in ("2026-12-24-doc-drift", "2026-12-25-deps-audit"):
            report, run_record = (
                added(f"maintenance/{kind}/{name}.md") for kind in ("reports", "runs")
            )
            others[f"another run's record, {name}"] = [REPORT, RUN_RECORD, run_record]
            others[f"a branch of another run, {name}"] = [report, run_record]
        for filename in (
            "MAINTENANCE.md",
            "maintenance/2026-12-24-deps-audit.md",
            "maintenance/other/2026-12-24-deps-audit.md",
            "maintenance/reports/README.md",
            "maintenance/reports/2026-12-24-deps-audit/notes.md",
            "maintenance/reports/2026-12-24-deps-audit.md.sh",
            "docs/maintenance/reports/2026-12-24-deps-audit.md",
        ):
            others[filename] = [REPORT, RUN_RECORD, added(filename)]
        for case, files in others.items():
            with self.subTest(case):
                job = self.run_job(files, GREEN, MERGED)
                self.assertFalse(job.red)
                self.assertEqual(job.calls, [FILES])


class Wait(JobCase):
    def test_a_red_check_stops_the_merge_and_is_named(self):
        for conclusion in ("failure", "cancelled", "timed_out", "action_required"):
            for names in (["review"], ["baseline"], ["review", "baseline"]):
                with self.subTest(conclusion=conclusion, checks=names):
                    checks = {"review": "success", "baseline": "success"}
                    checks |= dict.fromkeys(names, conclusion)
                    job = self.run_job(
                        [REPORT, RUN_RECORD], check_runs(**checks), GREEN, MERGED
                    )
                    self.assertTrue(job.red)
                    red_checks = ", ".join(f"{conclusion} {name}" for name in names)
                    self.assertIn(f"red checks: {red_checks}\n", job.log)
                    self.assertNotIn(MERGE, job.calls)

    def test_it_waits_for_the_review_and_for_every_running_check(self):
        job = self.run_job(
            [REPORT, RUN_RECORD],
            check_runs(),
            check_runs(baseline="success", **FACTORY_REVIEW),
            check_runs(baseline="success", review=None),
            check_runs(baseline=None, review="success"),
            GREEN,
            MERGED,
            DELETED,
        )
        self.assertFalse(job.red)
        self.assertEqual(
            job.calls,
            [FILES, *[CHECKS, "sleep 15"] * 4, CHECKS, MERGE, DELETE],
            job.log,
        )

    def test_a_check_that_never_ends_turns_the_job_red_before_its_timeout(self):
        # At the timeout GitHub would cancel the job, and no message would say why.
        job = self.run_job(
            [REPORT, RUN_RECORD],
            *[check_runs(review="success", baseline=None)] * 200,
        )
        self.assertTrue(job.red)
        self.assertIn("::error::Not merged", job.log)
        self.assertNotIn(MERGE, job.calls)
        (timeout_minutes,) = re.findall(r"(?m)^    timeout-minutes: (\d+)$", self.job)
        slept = re.findall(r"(?m)^sleep (\d+)$", "\n".join(job.calls))
        self.assertLess(sum(map(int, slept)), int(timeout_minutes) * 60)

    def test_a_failed_api_call_turns_the_job_red(self):
        # The merge too: GitHub refuses it when the branch or main has moved. The branch
        # then stays, or the PR would lose its commits.
        for calls, answers in (
            ([FILES], []),
            ([FILES, CHECKS], [[REPORT, RUN_RECORD]]),
            ([FILES, CHECKS, MERGE], [[REPORT, RUN_RECORD], GREEN]),
            ([FILES, CHECKS, MERGE, DELETE], [[REPORT, RUN_RECORD], GREEN, MERGED]),
        ):
            with self.subTest(failed=calls[-1]):
                job = self.run_job(*answers)
                self.assertTrue(job.red)
                self.assertEqual(job.calls, calls)


if __name__ == "__main__":
    unittest.main()
