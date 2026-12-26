"""Text helpers for tests/test_gate_shape.py: they cut a workflow's text into its blocks,
jobs and steps. They take text, not paths, so the gate mutations (tests/test_gate_mutations.py)
can run the guard against a mutated copy.
"""

from __future__ import annotations

import re

# A command that swallows its own exit code.
SWALLOWED = re.compile(
    r"\|\|\s*(?:true\b|:(?=\s|$|[;)])|exit\s+0\b|\(\s*exit\s+0\s*\)|echo\b)|\bset\s+\+e\b|;\s*(?:true|exit\s+0)\s*$"
)


def code_lines(text: str) -> list[str]:
    """TEXT's lines without blank and comment-only lines."""
    return [
        line
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def without_comment(line: str) -> str:
    return re.sub(r"\s+#.*$", "", line)


def without_tool_pin(line: str) -> str:
    """LINE with `uvx TOOL@VERSION` as `uvx TOOL` and `--with TOOL==VERSION` as
    `--with TOOL` (pins, guarded elsewhere)."""
    line = re.sub(r"(\buvx [\w.-]+)@\S+", r"\1", line)
    return re.sub(r"(--with [\w.-]+)==\S+", r"\1", line)


def without_download_pin(line: str) -> str:
    """LINE with an Azure `version=`/`sha256=` assignment's value as `<pin>` (guarded
    in tests/test_gate_template.py)."""
    return re.sub(r"^(\s*(?:version|sha256)=)\S+$", r"\1<pin>", line)


def children(lines: list[str], indent: int) -> dict[str, list[str]]:
    """The keys at INDENT in LINES, each with the lines below it (dedented, comments dropped)."""
    out: dict[str, list[str]] = {}
    key = None
    for line in lines:
        depth = len(line) - len(line.lstrip(" "))
        if depth == indent:
            key = line.strip().removesuffix(":").split(":")[0]
            value = without_comment(line).partition(":")[2].strip()
            out[key] = [value] if value else []
        elif depth > indent and key is not None:
            out[key].append(line[indent + 2 :])
    return out


def block(workflow: str, key: str) -> list[str]:
    """The code lines of the top-level block KEY, its `KEY:` line excluded."""
    lines = code_lines(workflow)
    for i, line in enumerate(lines):
        if line.startswith(f"{key}:"):
            rest = []
            for below in lines[i + 1 :]:
                if not below.startswith(" "):
                    break
                rest.append(below)
            if line.rstrip() != f"{key}:":
                rest.insert(0, "  " + line.partition(":")[2].strip())
            return rest
    raise AssertionError(f"no top-level {key}:")


def jobs_of(workflow: str) -> dict[str, list[str]]:
    return children(block(workflow, "jobs"), 2)


def job_steps(workflow: str, job: str) -> list[list[str]]:
    """Each step of JOB: its code lines, dedented by the step indent."""
    steps: list[list[str]] = []
    for line in children(jobs_of(workflow)[job], 0)["steps"]:
        if line.startswith("- "):
            steps.append([])
        steps[-1].append(line)
    return steps


def github_step(workflow: str, name: str) -> list[str]:
    """The step called NAME: its code lines, dedented, without `uses:` and `version:` lines
    (pins, guarded elsewhere)."""
    lines = code_lines(workflow)
    for i, line in enumerate(lines):
        if line.strip() == f"- name: {name}":
            indent = len(line) - len(line.lstrip(" "))
            step = [line[indent:]]
            for below in lines[i + 1 :]:
                if len(below) - len(below.lstrip(" ")) <= indent:
                    break
                step.append(below[indent:])
            return [
                without_tool_pin(s)
                for s in step
                if not re.match(r"\s*(?:- )?(?:uses|version):", s)
            ]
    raise AssertionError(f"no step {name!r}")


def azure_steps(pipeline: str) -> list[list[str]]:
    """Each Azure step: its code lines, dedented by the step indent."""
    steps: list[list[str]] = []
    for line in block(pipeline, "steps"):
        if line.startswith("  - "):
            steps.append([])
        steps[-1].append(line[2:])
    return steps


def azure_step(pipeline: str, display_name: str) -> list[str]:
    for step in azure_steps(pipeline):
        if f'  displayName: "{display_name}"' in step:
            return [without_download_pin(without_tool_pin(line)) for line in step]
    raise AssertionError(f"no Azure step {display_name!r}")
