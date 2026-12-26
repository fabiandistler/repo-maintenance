"""Guards the one-job shape of the shipped GitHub maintenance gate (#459).

GitHub rounds each job's minutes up to the next whole minute, so the gate's five short jobs
billed five minutes per run in a private repository. It now runs every check as a step of
one job. A step skips after an earlier failure unless its `if:` says otherwise, so every
step after the first check runs with `!cancelled()`: one red check does not hide the rest.
The R steps come last: they install the repository's own package, so its code runs only
after the other checks have read the files. tests/test_gate_shape.py pins the job set,
scopes and blocking steps of every gate; tests/test_gate_mutations.py (C..) breaks this
shape on purpose.

Run: python3 -m unittest tests/test_gate_one_job.py
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from tests.gate_shape_support import job_steps

ROOT = Path(__file__).resolve().parents[1]
GATE = "plugins/repo-maintenance/assets/ci/github-maintenance-gate.yml"

ONE_JOB = "maintenance-gate"
AFTER_FAILURE = "${{ !cancelled() }}"
PYTHON_PROJECT = (
    "${{ !cancelled() && hashFiles('pyproject.toml', 'requirements.txt') != '' }}"
)
R_PACKAGE = "${{ !cancelled() && hashFiles('DESCRIPTION') != '' }}"
# The gate's steps in order: the R steps come last, because they install the repository's own
# package (its code runs only after the other checks have read the files) and are slow.
ONE_JOB_STEPS = [
    "check out",
    "zizmor",
    "gitleaks",
    "invisible characters in instruction files",
    "set up uv",
    "ruff (default rules + project config)",
    "bandit",
    "set up R",
    "install lintr and the package",
    "lintr",
]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def step_name(step: list[str]) -> str:
    names = [
        line.partition(":")[2].strip()
        for line in step
        if re.match(r"(?:- |  )name:", line)
    ]
    if not names:
        raise AssertionError(f"step without a name: {step[0]!r}")
    return names[0]


class OneJobGateShape(unittest.TestCase):
    def test_step_order(self):
        steps = job_steps(read(GATE), ONE_JOB)
        self.assertEqual([step_name(step) for step in steps], ONE_JOB_STEPS)

    def test_every_step_after_the_first_check_runs_after_a_failure(self):
        steps = job_steps(read(GATE), ONE_JOB)
        names = [step_name(step) for step in steps]
        for step in steps[names.index("zizmor") + 1 :]:
            with self.subTest(step=step_name(step)):
                conditions = [
                    line.partition(":")[2].strip()
                    for line in step
                    if line.startswith("  if:")
                ]
                self.assertEqual(len(conditions), 1, "one if:")
                self.assertRegex(conditions[0], r"^\$\{\{ !cancelled\(\)(?: && | \}\})")


if __name__ == "__main__":
    unittest.main()
