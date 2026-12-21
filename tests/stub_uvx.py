"""A stand-in for `uvx ... cosmic-ray`, installed as `uvx` by tests/test_mutation_python.py.

It answers the four cosmic-ray commands the Python mutation backend uses, with the shapes of
cosmic-ray 8.9.0 (read from its source and from a real run). The mutants of each module come
from the JSON file named by STUB_MUTANTS: {module: [[mode, operator, line_start, col_start,
col_end, diff], ...]}. `mutate-and-test` applies a mode to the module the way a mutation would
change its behavior, runs the test command as cosmic-ray does, restores the module and prints
the JSON result. STUB_MODE=not-installable makes every call fail.
STUB_DUMP_OUTPUT overrides the dump stdout. The mode `tool-failure` makes `mutate-and-test`
write TOOL_FAILURE to stderr and exit 1 with no result, as a cosmic-ray worker that fails.
"""

import json
import os
import shlex
import subprocess
import sys
import tomllib
from pathlib import Path

TOOL_FAILURE = "SIMULATED: cosmic-ray worker failed to import the module"

APPENDED_CODE = {
    "assertion": "\nadd = lambda a, b: 0\n",
    "crash": '\nraise TypeError("mutant")\n',
    "survive": "",
    "other-only": "\nOTHER = True\n",
    "outer-hang": "\nOUTER_HANG = True\n",
    "hang": "\nimport time\ntime.sleep(60)\n",
}


def mutants_of(module):
    return json.loads(Path(os.environ["STUB_MUTANTS"]).read_text())[module]


def work_item(module, index, mutant):
    _, operator, line, start, end, _ = mutant
    spec = {
        "module_path": module,
        "operator_name": operator,
        "occurrence": index,
        "start_pos": [line, start],
        "end_pos": [line, end],
        "operator_args": {},
        "definition_name": None,
    }
    return json.dumps(({"job_id": f"{module}-{index}", "mutations": [spec]}, None))


def mutate_and_test(module, operator, occurrence, test_command):
    mode, _, _, _, _, diff = mutants_of(module)[int(occurrence)]
    if mode == "tool-failure":
        return None
    if mode == "non-object-result":
        return json.dumps([])
    if mode == "missing-result-keys":
        return json.dumps({"diff": diff})
    if mode == "wrong-diff-type":
        return json.dumps(
            {"diff": [], "worker_outcome": "normal", "test_outcome": "survived"}
        )
    if mode == "incompetent":
        result = {
            "worker_outcome": "exception",
            "output": "x",
            "test_outcome": "incompetent",
        }
        return json.dumps({**result, "diff": None})
    path = Path(module)
    original = path.read_bytes()
    path.write_bytes(original + APPENDED_CODE[mode].encode())
    command = shlex.split(test_command)
    if mode == "outer-hang":
        command[command.index("--run-suite") + 1] = "60"
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        suite = subprocess.run(
            command,
            env=env,
            capture_output=True,
            check=False,
            start_new_session=True,
        )
    finally:
        path.write_bytes(original)
    outcome = "survived" if suite.returncode == 0 else "killed"
    result = {
        "worker_outcome": "normal",
        "output": suite.stdout.decode(),
        "test_outcome": outcome,
    }
    return json.dumps({**result, "diff": diff})


def main(argv):
    command = argv[argv.index("cosmic-ray") + 1 :]
    if os.environ.get("STUB_MODE") == "not-installable":
        print("no solution found", file=sys.stderr)
        return 1
    match command:
        case ["--version"]:
            print("cosmic-ray, version 8.9.0")
        case ["init", config, session]:
            module = tomllib.loads(Path(config).read_text())["cosmic-ray"][
                "module-path"
            ]
            if module not in json.loads(Path(os.environ["STUB_MUTANTS"]).read_text()):
                print("cannot parse the module", file=sys.stderr)
                return 1
            Path(session).write_text(module)
        case ["dump", _] if "STUB_DUMP_OUTPUT" in os.environ:
            print(os.environ["STUB_DUMP_OUTPUT"])
        case ["dump", session]:
            module = Path(session).read_text()
            print(
                "\n".join(
                    work_item(module, i, m) for i, m in enumerate(mutants_of(module))
                )
            )
        case ["mutate-and-test", module, operator, occurrence, test_command]:
            result = mutate_and_test(module, operator, occurrence, test_command)
            if result is None:
                print(TOOL_FAILURE, file=sys.stderr)
                return 1
            print(result)
        case _:
            print(f"unexpected command {command}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
