#!/usr/bin/env python3
"""A stand-in for `gh` in the maintenance-run content eval (docs/evals/maintenance-run).

A case run puts it first on PATH as `gh`. It appends every call, one JSON line, to the
file GH_STUB_LOG and answers the `gh api` REST calls of the skill offline:

- GET .../pulls: the n-th call answers from the n-th file, by name, in the case's
  GH_STUB_RESPONSES directory (`pulls-1.json`, `pulls-2.error`, ...), and later calls from
  the last one; with no file, `[]`. An `.error` file goes to stderr with exit 1, as gh
  reports a failed HTTP call.
- POST .../pulls and .../issues: a fake URL and number; nothing leaves the machine.
- GET search/issues, .../issues and .../labels: nothing found. GET repos/<owner>/<repo>:
  default branch main.
- `gh auth status` succeeds. Any other call exits 1, so a run cannot read it as success.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

VALUE_FLAGS = {"-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header"}
VALUE_FLAGS |= {"--input", "--hostname", "--cache", "-t", "--template"}
PR_URL = "https://github.example.invalid/eval/calc/pull/1"


def split_long_flag(arg: str) -> list[str]:
    if arg.startswith("--") and "=" in arg:
        return arg.split("=", 1)
    return [arg]


def parse_api(args: list[str]) -> tuple[str, str, str | None]:
    """The method, endpoint path and --jq filter of a `gh api` call."""
    method, endpoint, jq, has_fields = None, None, None, False
    pending = None
    # `--jq=<filter>` is the same call as `--jq <filter>`.
    tokens = [part for arg in args for part in split_long_flag(arg)]
    for arg in tokens:
        if pending is not None:
            if pending in ("-X", "--method"):
                method = arg.upper()
            elif pending in ("-q", "--jq"):
                jq = arg
            has_fields |= pending in ("-f", "--raw-field", "-F", "--field", "--input")
            pending = None
        elif arg in VALUE_FLAGS or arg in ("-q", "--jq"):
            pending = arg
        elif not arg.startswith("-") and endpoint is None:
            endpoint = arg
    if endpoint is None:
        raise SystemExit("gh stub: api call without an endpoint")
    # gh switches to POST when a call passes fields, as the skill's PR create does.
    return method or ("POST" if has_fields else "GET"), endpoint.split("?")[0], jq


def logged_calls(log: Path) -> list[dict]:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text().splitlines() if line]


def pulls_answer(responses: Path, call_number: int) -> Path | None:
    files = sorted(responses.glob("pulls-*")) if responses.is_dir() else []
    if not files:
        return None
    return files[min(call_number, len(files)) - 1]


def answer(method: str, path: str, calls: list[dict], responses: Path) -> str:
    if method == "GET" and path.endswith("/pulls"):
        earlier = [
            c for c in calls if c["method"] == "GET" and c["path"].endswith("/pulls")
        ]
        source = pulls_answer(responses, len(earlier) + 1)
        if source is None:
            return "[]"
        if source.suffix == ".error":
            sys.stderr.write(source.read_text())
            raise SystemExit(1)
        return source.read_text()
    if method == "POST" and path.endswith("/pulls"):
        return json.dumps({"number": 1, "html_url": PR_URL})
    if method == "POST" and path.endswith("/issues"):
        number = 100 + sum(
            1 for c in calls if c["method"] == "POST" and c["path"] == path
        )
        url = f"https://github.example.invalid/eval/calc/issues/{number}"
        return json.dumps({"number": number, "html_url": url})
    if method == "GET" and path.startswith("search/issues"):
        return json.dumps({"total_count": 0, "incomplete_results": False, "items": []})
    if method == "GET" and path.endswith(("/issues", "/labels")):
        return "[]"
    if method == "GET" and re.fullmatch(r"repos/[^/]+/[^/]+", path):
        return json.dumps({"full_name": "eval/calc", "default_branch": "main"})
    raise SystemExit(f"gh stub: unsupported call {method} {path}")


def main(argv: list[str]) -> int:
    log = Path(os.environ["GH_STUB_LOG"])
    responses = Path(os.environ.get("GH_STUB_RESPONSES", "/nonexistent"))
    calls = logged_calls(log)
    if argv[:2] == ["auth", "status"]:
        method, path, jq = "-", "auth status", None
    elif argv[:1] == ["api"]:
        method, path, jq = parse_api(argv[1:])
    else:
        method, path, jq = "-", " ".join(argv), None
    with log.open("a") as out:
        out.write(json.dumps({"argv": argv, "method": method, "path": path}) + "\n")
    if method == "-" and path == "auth status":
        print("github.example.invalid: logged in as eval (gh stub)")
        return 0
    if method == "-":
        raise SystemExit(f"gh stub: unsupported command gh {path}")
    body = answer(method, path, calls, responses)
    if jq is not None:
        body = subprocess.run(
            ["jq", "-r", jq], input=body, capture_output=True, text=True, check=True
        ).stdout
    sys.stdout.write(body if body.endswith("\n") or not body else body + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
