"""The target repo both scripts work on: its top level, found from the working directory."""

from __future__ import annotations

import subprocess
from pathlib import Path

from maintenance_assets.errors import RepoProblem


def repo_root() -> Path:
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RepoProblem("Not inside a Git repository: run from the target repo.")
    return Path(proc.stdout.strip())
