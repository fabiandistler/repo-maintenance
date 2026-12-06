#!/usr/bin/env python3
"""Process-group supervision and the git work tree for the Python mutation backend."""

import fcntl
import os
import signal
import subprocess
import sys
from contextlib import contextmanager, suppress
from pathlib import Path


def available_cpus():
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def run_suite_with_timeout(seconds, state_path, command):
    """Run inside cosmic-ray's test session, with both timeouts able to stop it."""
    runner_group = os.getpid()
    with locked_runner_state(state_path) as state:
        if state.read() or os.getsid(0) != runner_group:
            return 125
        # The outer timeout takes the same lock before closing this invocation.
        write_runner_state(state, str(runner_group))
        try:
            suite = subprocess.Popen(command)
        except OSError:
            write_runner_state(state, "")
            raise
    try:
        status = suite.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        with locked_runner_state(state_path) as state:
            write_runner_state(state, "timeout")
            # cosmic-ray created this session for the runner and its suite alone.
            os.killpg(runner_group, signal.SIGKILL)
        return 124
    with locked_runner_state(state_path) as state:
        write_runner_state(state, "")
    return status


@contextmanager
def locked_runner_state(path):
    with open(path, "r+", encoding="utf-8") as state:
        fcntl.flock(state, fcntl.LOCK_EX)
        yield state


def write_runner_state(state, value):
    state.seek(0)
    state.write(value)
    state.truncate()
    state.flush()


def stop_timed_out_tool(tool, state_path):
    with locked_runner_state(state_path) as state:
        suite_state = state.read()
        write_runner_state(state, "cancelled")
        with suppress(ProcessLookupError):
            os.killpg(tool.pid, signal.SIGKILL)
        if suite_state.isdecimal():
            with suppress(ProcessLookupError):
                os.killpg(int(suite_state), signal.SIGKILL)
    tool.wait()
    return "timeout" if suite_state == "timeout" else "tool-error"


def make_work_tree(tree, names):
    """Index the listed NAMES copied to TREE in a new repository there (#280).

    Tests that run git ls-files then see the checkout's files, tracked ignored ones too.
    No commit, no hooks, no global or system config. A submodule copied whole is indexed as
    plain files, not as a gitlink, unless its copied .git file still resolves (it is
    relative to the checkout). Raises like subprocess.run.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    copied = [name for name in names if name and os.path.lexists(Path(tree, name))]
    listing = "\0".join(copied).encode("utf-8")
    for step, stdin in (
        (["init", "-q", "--template="], b""),
        (["add", "-f", "--pathspec-from-file=-", "--pathspec-file-nul"], listing),
    ):
        subprocess.run(
            ["git", "-C", str(tree), "--literal-pathspecs", *step],
            input=stdin,
            env=env,
            capture_output=True,
            check=True,
        )


def main(argv):
    if len(argv) < 5 or argv[0] != "--run-suite" or argv[3] != "--":
        print(
            "usage: maintenance_mutation_suite.py --run-suite SECONDS STATE -- COMMAND",
            file=sys.stderr,
        )
        return 2
    return run_suite_with_timeout(float(argv[1]), Path(argv[2]), argv[4:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
