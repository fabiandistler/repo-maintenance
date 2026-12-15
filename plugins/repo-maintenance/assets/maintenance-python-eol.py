#!/usr/bin/env python3
"""maintenance-python-eol - flag a Python project that still admits an end-of-life interpreter.

When a Python minor version reaches end of life, nothing in the repo changes, so nothing
turns red: `requires-python = ">=3.10"` stays valid, `.python-version` keeps pinning 3.10,
and the drift only surfaces when a dependency drops the old version. This check reads both
and compares their minor versions against the release table on endoflife.date.

Checked:

- `[project].requires-python` in pyproject.toml: its LOWER bound (`>=`, `>`, `~=`, `==`).
  Flagged when any EOL version lies at or above it; no lower bound admits every version.
  A pyproject.toml without requires-python (no `[project]` table included, as in a
  Poetry-only project; `[tool.poetry.dependencies].python` is not read) admits every
  version too and is flagged the same way.
  An upper bound is not checked - "newest Python missing from the CI matrix" is a
  different question with its own false positives.
- `.python-version` in the repo root: every pinned version (uv / pyenv format,
  `cpython-` prefix allowed).

Not checked: the CI matrix, `tox.ini`, `noxfile.py`, Dockerfiles, `runtime.txt`.

Exit codes (--mode block fails loudly instead of passing a gate that checked nothing;
--mode report exits 0 in those cases and prints a warning annotation):
  0  no finding, or --mode report (findings become warning annotations)
  1  --mode block and at least one finding
  2  bad arguments
  3  --mode block and the EOL table could not be read: the --eol-data file is missing
     or unreadable, or the table is not in the endoflife.date format
  6  --mode block and endoflife.date is unreachable (HTTP 403/5xx, DNS, proxy, timeout)
     - re-run the job
Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md
(repo fabiandistler/repo-maintenance).

Source: forge pass 2026-10-13 on Simon Willison's newsletter of 2026-10-12
("Hello Python 3.15, goodbye 3.10"), approved as candidate 3.
Part of: plugin `repo-maintenance`; run by the workflow `maintenance-python-eol`.

Usage:   scripts/maintenance-python-eol.py [--mode block|report] [--eol-data <file.json>]
         [--root <dir>]
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import sys
import tomllib
import urllib.request
from dataclasses import dataclass
from pathlib import Path

EOL_URL = "https://endoflife.date/api/v1/products/python"
TIMEOUT_S = 20

# A specifier that sets a lower bound. `<`, `<=` and `!=` do not. A bare major
# (`>=3`) counts as minor 0.
LOWER_BOUND_RE = re.compile(r"(>=|~=|==|>)\s*(\d+)(?:\.(\d+))?")
VERSION_RE = re.compile(r"^(?:cpython-)?(\d+)\.(\d+)")


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    version: str
    eol_from: str
    detail: str


class EolTableUnreachable(Exception):
    """endoflife.date did not deliver the table; the run environment lacks access."""


def download_eol_table() -> str:
    """The Python release table from endoflife.date, as JSON text."""
    # Fixed https URL, no user input: bandit B310 does not apply.
    req = urllib.request.Request(
        EOL_URL, headers={"User-Agent": "maintenance-python-eol"}
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:  # nosec B310
            body = resp.read()
    except (OSError, http.client.HTTPException) as exc:
        # URLError (HTTP 403/5xx, DNS, proxy) and TimeoutError are OSErrors; a
        # connection cut while reading raises HTTPException (IncompleteRead).
        raise EolTableUnreachable(f"{type(exc).__name__}: {exc}") from exc
    return body.decode("utf-8")


def load_eol_table(path: str | None) -> dict[str, str]:
    """Map minor version ("3.10") to its EOL date for every release marked EOL."""
    raw = Path(path).read_text(encoding="utf-8") if path else download_eol_table()
    data = json.loads(raw)
    # A table of another shape (the older v0 list, a list or string where an
    # object belongs) must raise TypeError or ValueError, so main() exits 3, not 1.
    if not isinstance(data, dict):
        raise TypeError(f"top level is a JSON {type(data).__name__}, not an object")
    result = data["result"]
    if not isinstance(result, dict):
        raise TypeError(f'"result" is a JSON {type(result).__name__}, not an object')
    releases = result["releases"]
    if not isinstance(releases, list):
        raise TypeError(f'"releases" is a JSON {type(releases).__name__}, not a list')
    eol = {}
    for r in releases:
        if not isinstance(r, dict):
            raise TypeError(f"a release is a JSON {type(r).__name__}, not an object")
        if not r.get("isEol"):
            continue
        name = r.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"\d+\.\d+", name):
            raise ValueError(f"EOL release name {name!r} is not a minor version")
        eol[name] = str(r.get("eolFrom") or "?")
    if not eol:
        # The real table always has EOL releases; none means the format changed.
        raise ValueError("no release marked EOL")
    return eol


def lower_bound(spec: str) -> str | None:
    """Lowest minor version admitted by a requires-python specifier, or None."""
    bounds = [
        (int(major), int(minor or 0))
        for _, major, minor in LOWER_BOUND_RE.findall(spec)
    ]
    if not bounds:
        return None
    major, minor = max(bounds)
    return f"{major}.{minor}"


def minor_key(version: str) -> tuple[int, int]:
    major, minor = version.split(".")[:2]
    return int(major), int(minor)


def newest_admitted_eol(bound: str | None, eol: dict[str, str]) -> str | None:
    """Newest EOL minor version at or above the lower bound. No bound admits every version."""
    floor = minor_key(bound) if bound else (0, 0)
    admitted = [v for v in eol if minor_key(v) >= floor]
    return max(admitted, key=minor_key) if admitted else None


def line_of(text: str, needle: str) -> int:
    for i, line in enumerate(text.splitlines(), start=1):
        if needle in line:
            return i
    return 1


PROJECT_HEADER_RE = re.compile(r"^[ \t]*\[project\][ \t]*(#.*)?$", re.MULTILINE)


def project_header_line(text: str) -> int:
    """Line of the `[project]` table header; a comment naming it does not count."""
    m = PROJECT_HEADER_RE.search(text)
    return text.count("\n", 0, m.start()) + 1 if m else 1


def check_pyproject(root: Path, eol: dict[str, str]) -> list[Finding]:
    path = root / "pyproject.toml"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    data = tomllib.loads(text)
    project = data.get("project")
    spec = project.get("requires-python") if isinstance(project, dict) else None
    # A missing requires-python admits every version, like a specifier without a
    # lower bound; passing it would let a PR turn the gate green by deleting it.
    admitted = newest_admitted_eol(lower_bound(spec) if spec is not None else None, eol)
    if admitted is None:
        return []
    if spec is not None:
        line = line_of(text, "requires-python")
        detail = f'requires-python = "{spec}" still admits Python {admitted}'
    elif isinstance(project, dict):
        line = project_header_line(text)
        detail = (
            "[project] sets no requires-python, so it admits every Python"
            f" version, including {admitted}; fix: add a supported lower bound,"
            ' e.g. requires-python = ">=3.12"'
        )
    else:
        line = 1
        tool = data.get("tool")
        poetry = isinstance(tool, dict) and "poetry" in tool
        detail = (
            "no [project] table with requires-python"
            + (" ([tool.poetry.dependencies].python is not read)" if poetry else "")
            + f", so every Python version is admitted, including {admitted}"
            + "; fix: add a [project] table with name, version"
            + ' (or dynamic = ["version"]) and a supported requires-python'
            + ' lower bound (e.g. ">=3.12")'
            + (
                ", mirroring the Poetry python bound (Poetry 2 reads [project];"
                " see its migration from [tool.poetry])"
                if poetry
                else ""
            )
        )
    return [
        Finding(
            file="pyproject.toml",
            line=line,
            version=admitted,
            eol_from=eol[admitted],
            detail=detail,
        )
    ]


def check_python_version(root: Path, eol: dict[str, str]) -> list[Finding]:
    path = root / ".python-version"
    if not path.is_file():
        return []
    findings = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        m = VERSION_RE.match(line.strip())
        if not m:
            continue
        minor = f"{m.group(1)}.{m.group(2)}"
        if minor in eol:
            findings.append(
                Finding(
                    file=".python-version",
                    line=i,
                    version=minor,
                    eol_from=eol[minor],
                    detail=f"pins Python {line.strip()}",
                )
            )
    return findings


def write_summary(findings: list[Finding], mode: str) -> None:
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary:
        return
    lines = ["## Python end of life", ""]
    if not findings:
        lines.append("No end-of-life Python version admitted.")
    else:
        lines += ["| File | Finding | EOL since |", "|---|---|---|"]
        lines += [
            f"| `{f.file}:{f.line}` | {f.detail} | {f.eol_from} |" for f in findings
        ]
        lines += [
            "",
            f"Mode: `{mode}`. Raise the lower bound to the oldest supported version.",
        ]
    with open(summary, "a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mode", choices=("block", "report"), default="report")
    ap.add_argument(
        "--eol-data", help="local copy of the endoflife.date JSON (tests, offline)"
    )
    ap.add_argument(
        "--root", default=".", help="repo root (default: current directory)"
    )
    args = ap.parse_args(argv)
    level = "error" if args.mode == "block" else "warning"

    try:
        eol = load_eol_table(args.eol_data)
    except EolTableUnreachable as exc:
        print(
            f"::{level}::maintenance-python-eol: endoflife.date unreachable ({exc})."
            " Nothing was checked."
        )
        return 6 if args.mode == "block" else 0
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(
            f"::{level}::maintenance-python-eol: EOL table not read"
            f" ({type(exc).__name__}: {exc}). Nothing was checked."
        )
        return 3 if args.mode == "block" else 0

    root = Path(args.root)
    findings = check_pyproject(root, eol) + check_python_version(root, eol)

    for f in findings:
        print(
            f"::{level} file={f.file},line={f.line}::{f.detail} - end of life since {f.eol_from}"
        )
    if not findings:
        print("No end-of-life Python version admitted.")
    write_summary(findings, args.mode)

    return 1 if findings and args.mode == "block" else 0


if __name__ == "__main__":
    sys.exit(main())
