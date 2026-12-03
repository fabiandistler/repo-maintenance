"""Offline tests for maintenance-mutation-python (#238), the Python backend of the
mutation-survivors job (#236).

cosmic-ray is the stub `uvx` of tests/stub_uvx.py; the test suites it runs, the sitecustomize
hook and the scanner that reads the records are real. Run: python3 -m unittest
tests/test_mutation_python.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import suppress
from pathlib import Path
from unittest.mock import patch

ASSETS = Path(__file__).resolve().parents[1] / "plugins/repo-maintenance/assets"
BACKEND = ASSETS / "maintenance-mutation-python"
STUB = Path(__file__).with_name("stub_uvx.py")

CALC = textwrap.dedent("""\
    def add(a: int, b: int) -> int:
        return a + b


    def scale(x: int | None = 1 + 2) -> int | None:
        return x
    """)
SCALE_LINE = CALC.splitlines()[4]
TEST_CALC = textwrap.dedent("""\
    import time
    import unittest

    import calc


    class CalcTest(unittest.TestCase):
        def setUp(self):
            time.sleep(0.2)  # a baseline long enough that 10x it is not startup noise

        def test_add(self):
            self.assertEqual(calc.add(1, 2), 3)
    """)
TEST_OTHER = textwrap.dedent("""\
    import unittest

    import calc


    class OtherTest(unittest.TestCase):
        def test_nothing_else_is_defined(self):
            self.assertFalse(hasattr(calc, "OTHER"))
    """)
DIFF = (
    "--- mutation diff ---\n--- a/calc.py\n+++ b/calc.py\n@@ -1,3 +1,3 @@\n"
    "-    return a + b\n+    return a * b\n"
)


def mutant(mode: str, operator: str, line: int = 2, start: int = 11, end: int = 12):
    return [mode, operator, line, start, end, DIFF]


# The `|` of the annotation and the `+` of the default value are on the same line (5).
ANNOTATION_BAR = [SCALE_LINE.index("|"), SCALE_LINE.index("|") + 1]
DEFAULT_PLUS = [SCALE_LINE.index("+"), SCALE_LINE.index("+") + 1]


def load_backend():
    loader = importlib.machinery.SourceFileLoader(
        "maintenance_mutation_python", str(BACKEND)
    )
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class BackendCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        # `python3` for the backend's shebang and for the scanner test; the stub is `uvx`.
        (self.bin / "python3").symlink_to(sys.executable)
        uvx = self.bin / "uvx"
        uvx.write_text(f"#!{sys.executable}\n" + STUB.read_text(encoding="utf-8"))
        uvx.chmod(0o755)
        self.make_repo(
            {
                "calc.py": CALC,
                "tests/test_calc.py": TEST_CALC,
                "tests/test_other.py": TEST_OTHER,
            }
        )
        self.mutants: dict[str, list] = {}
        self.env = {}

    def make_repo(self, files: dict[str, str]) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        for name, text in files.items():
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text(text, encoding="utf-8")

    def run_backend(
        self, budget: int, *files: str, path: str | None = None, entry_point=BACKEND
    ):
        mutants = self.tmp / "mutants.json"
        mutants.write_text(json.dumps(self.mutants))
        env = {
            **os.environ,
            "PATH": path
            if path is not None
            else f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "STUB_MUTANTS": str(mutants),
            **self.env,
        }
        return subprocess.run(
            [sys.executable, str(entry_point), str(budget), *files],
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )

    def records(self, *args, **kwargs) -> list[str]:
        done = self.run_backend(*args, **kwargs)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout.splitlines()


class Records(BackendCase):
    def test_kills_are_split_survivors_are_rechecked_and_annotations_are_filtered(self):
        self.mutants["calc.py"] = [
            mutant("assertion", "core/ReplaceAddWithSub"),
            mutant("crash", "core/ReplaceAddWithRaise"),
            mutant("survive", "core/ReplaceAddWithMul"),
            # Survives the narrow suite (tests/test_calc*.py), is killed by the full one.
            mutant("other-only", "core/AddOther"),
            mutant("incompetent", "core/Incompetent"),
            # Same line as the annotation: the default value is a mutant to judge, the bar is not.
            mutant("assertion", "core/DefaultPlus", 5, *DEFAULT_PLUS),
            mutant("assertion", "core/AnnotationBar", 5, *ANNOTATION_BAR),
        ]
        records = self.records(300, "calc.py")
        self.assertEqual(
            [r for r in records if not r.startswith("finding")],
            [
                "count planned 7",
                "count filtered 1",
                "count assertion 3",
                "count crash 1",
                "count timeout 0",
                "count tool-error 1",
                "count survived 1",
                "filtered annotation 1",
            ],
        )
        (finding,) = [r for r in records if r.startswith("finding")]
        fields = finding.removeprefix("finding ").split("\t")
        self.assertEqual(
            fields[:4],
            [
                "calc.py",
                "2",
                "core/ReplaceAddWithMul",
                "`return a + b` → `return a * b`",
            ],
        )
        # Runnable: applies the mutant, runs the full suite, restores the file.
        command = shlex.split(fields[4])
        self.assertEqual(
            command[:-1],
            [
                "uvx",
                "--exclude-newer",
                "2026-11-17T00:00:00Z",
                "--from",
                "cosmic-ray==8.9.0",
                "cosmic-ray",
                "mutate-and-test",
                "calc.py",
                "core/ReplaceAddWithMul",
                "2",
            ],
        )
        self.assertEqual(
            shlex.split(command[-1]),
            [sys.executable, "-m", "unittest", "discover", "-f", "-s", "tests"],
        )
        self.assertEqual((self.repo / "calc.py").read_text(encoding="utf-8"), CALC)

    def test_baseline_and_mutants_use_the_backend_interpreter(self):
        python_on_path = self.bin / "python3"
        python_on_path.unlink()
        failing_executable = shutil.which("false")
        assert failing_executable is not None
        python_on_path.symlink_to(failing_executable)
        self.mutants["calc.py"] = [
            mutant("assertion", "core/A"),
            mutant("survive", "core/S"),
        ]
        records = self.records(300, "calc.py")
        self.assertIn("count assertion 1", records)
        self.assertIn("count survived 1", records)

    def test_a_submodule_directory_is_copied_with_the_tree(self):
        (self.repo / "vendor/lib").mkdir(parents=True)
        (self.repo / "vendor/lib/data.txt").write_text("x", encoding="utf-8")
        gitlink = "160000,0123456789012345678901234567890123456789,vendor/lib"
        subprocess.run(
            ["git", "update-index", "--add", "--cacheinfo", gitlink],
            cwd=self.repo,
            check=True,
        )
        self.mutants["calc.py"] = [mutant("survive", "core/S")]
        self.assertIn("count survived 1", self.records(300, "calc.py"))

    def test_a_mutant_over_ten_times_the_baseline_is_a_timeout(self):
        self.mutants["calc.py"] = [mutant("hang", "core/Hang")]
        self.assertIn("count timeout 1", self.records(300, "calc.py"))

    def test_a_tool_timeout_stops_suite_descendants_and_discards_the_copy(self):
        self.mutants["calc.py"] = [
            mutant("outer-hang", "core/A"),
            mutant("assertion", "core/B"),
        ]
        processes = self.tmp / "suite-processes"
        self.env["STUB_SUITE_PROCESSES"] = str(processes)
        (self.repo / "tests/test_calc.py").write_text(
            textwrap.dedent("""\
                import os
                import subprocess
                import sys
                import time
                import unittest
                from pathlib import Path

                import calc


                class CalcTest(unittest.TestCase):
                    def test_add(self):
                        if getattr(calc, "OUTER_HANG", False):
                            child = subprocess.Popen(
                                [sys.executable, "-c", "import time; time.sleep(60)"],
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                            )
                            Path(os.environ["STUB_SUITE_PROCESSES"]).write_text(
                                f"{os.getpid()} {child.pid}"
                            )
                            child.wait()
                        time.sleep(0.2)
                        self.assertEqual(calc.add(1, 2), 3)
                """),
            encoding="utf-8",
        )
        entry_point = self.tmp / "short-tool-deadline.py"
        entry_point.write_text(
            "import runpy, sys\n"
            f"main = runpy.run_path({str(BACKEND)!r})['main']\n"
            "main.__globals__['TOOL_SLACK_SECONDS'] = 0\n"
            "main.__globals__['os'].sched_getaffinity = lambda pid: {0}\n"
            "raise SystemExit(main(sys.argv[1:]))\n",
            encoding="utf-8",
        )

        def process_ids():
            return [int(pid) for pid in processes.read_text().split()]

        def cleanup_processes():
            if processes.exists():
                for pid in process_ids():
                    with suppress(ProcessLookupError):
                        os.kill(pid, signal.SIGKILL)

        self.addCleanup(cleanup_processes)
        records = self.records(300, "calc.py", entry_point=entry_point)
        self.assertTrue(processes.exists(), "the timed-out suite never started")
        for pid in process_ids():
            stat_file = Path(f"/proc/{pid}/stat")
            with suppress(FileNotFoundError):
                self.assertEqual(stat_file.read_text().split(") ", 1)[1][0], "Z")
        self.assertIn("count tool-error 1", records)
        self.assertIn("count timeout 0", records)
        self.assertIn("count assertion 1", records)

    def test_budget_counts_filtered_mutants_and_defers_whole_files(self):
        self.mutants["calc.py"] = [mutant("assertion", f"core/A{i}") for i in range(3)]
        self.mutants["util.py"] = [mutant("assertion", "core/B")]
        (self.repo / "util.py").write_text("x = 1\n", encoding="utf-8")
        records = self.records(3, "calc.py", "util.py")
        self.assertIn("count planned 3", records)
        self.assertIn("deferred util.py", records)

    def test_a_first_file_over_the_budget_is_sampled_down_to_it(self):
        self.mutants["calc.py"] = [mutant("assertion", f"core/A{i}") for i in range(5)]
        self.assertIn("count planned 2", self.records(2, "calc.py"))


class ExitStatus(BackendCase):
    def first_line(self, done) -> str:
        return done.stdout.splitlines()[0]

    def test_no_uvx_is_blocked(self):
        done = self.run_backend(300, "calc.py", path=str(self.tmp))
        self.assertEqual(
            (done.returncode, self.first_line(done)), (6, "uvx not on PATH")
        )

    def test_missing_git_is_blocked(self):
        done = self.run_backend(300, "calc.py", path=str(self.bin))
        self.assertEqual(
            (done.returncode, done.stdout, done.stderr), (6, "git not on PATH\n", "")
        )

    def test_failed_git_listing_is_skipped(self):
        git = self.bin / "git"
        git.write_text("#!/bin/sh\necho 'internal path' >&2\nexit 128\n")
        git.chmod(0o755)
        done = self.run_backend(300, "calc.py")
        self.assertEqual(
            (done.returncode, done.stdout, done.stderr),
            (10, "git could not list files for the working copy\n", ""),
        )

    def test_a_non_repository_is_skipped(self):
        shutil.rmtree(self.repo / ".git")
        done = self.run_backend(300, "calc.py")
        self.assertEqual(
            (done.returncode, done.stdout, done.stderr),
            (10, "git could not list files for the working copy\n", ""),
        )

    def test_the_suite_runner_only_starts_in_an_active_tool_session(self):
        state = self.tmp / "runner-state"
        marker = self.tmp / "suite-ran"
        for state_text, new_session in (("", False), ("cancelled", True)):
            with self.subTest(state=state_text, new_session=new_session):
                state.write_text(state_text, encoding="utf-8")
                done = subprocess.run(
                    [
                        sys.executable,
                        str(BACKEND),
                        "--run-suite",
                        "1",
                        str(state),
                        "--",
                        sys.executable,
                        "-c",
                        f"from pathlib import Path; Path({str(marker)!r}).touch()",
                    ],
                    check=False,
                    start_new_session=new_session,
                )
                self.assertEqual(done.returncode, 125)
                self.assertFalse(marker.exists())

    def test_cosmic_ray_that_does_not_install_is_blocked(self):
        self.env["STUB_MODE"] = "not-installable"
        done = self.run_backend(300, "calc.py")
        self.assertEqual(done.returncode, 6)
        self.assertIn("cosmic-ray==8.9.0", self.first_line(done))

    def test_a_red_baseline_is_skipped(self):
        (self.repo / "tests/test_red.py").write_text(
            "import unittest\n\n\nclass Red(unittest.TestCase):\n"
            "    def test_red(self):\n        self.fail()\n",
            encoding="utf-8",
        )
        done = self.run_backend(300, "calc.py")
        self.assertEqual(
            (done.returncode, self.first_line(done)),
            (10, "baseline suite red in a clean copy of the tree"),
        )

    def test_no_test_directory_is_skipped(self):
        self.make_repo({"calc.py": CALC})
        done = self.run_backend(300, "calc.py")
        self.assertEqual(
            (done.returncode, self.first_line(done)),
            (10, "no tests/ or test/ directory"),
        )

    def test_a_file_cosmic_ray_cannot_enumerate_fails_the_sanity_check(self):
        done = self.run_backend(
            300, "calc.py"
        )  # no mutants entry: the stub's init fails
        self.assertEqual(
            (done.returncode, self.first_line(done)),
            (11, "cosmic-ray cannot enumerate the mutants of calc.py"),
        )


class CrashHook(unittest.TestCase):
    """The sitecustomize hook the backend puts first on PYTHONPATH."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.hook = self.tmp / "hook"
        self.hook.mkdir()
        load_backend().write_hook(self.hook)
        self.crash_log = self.tmp / "crashes"

    def run_python(self, code: str, *path: Path) -> subprocess.CompletedProcess[str]:
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join(map(str, [self.hook, *path])),
            "MAINTENANCE_MUTATION_CRASH_LOG": str(self.crash_log),
        }
        return subprocess.run(
            [sys.executable, "-c", code],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_the_crash_plugin_is_appended_to_target_pytest_plugins(self):
        backend = load_backend()
        for plugins in ("", "target_plugin,target_other_plugin"):
            with (
                self.subTest(plugins=plugins),
                patch.dict(os.environ, {"PYTEST_PLUGINS": plugins}),
            ):
                suite_environment = backend.suite_env(self.hook, self.crash_log)
                expected = plugins.split(",") if plugins else []
                self.assertEqual(
                    suite_environment["PYTEST_PLUGINS"].split(","),
                    [*expected, "maintenance_mutation_crashlog"],
                )

    def test_the_target_sitecustomize_still_runs(self):
        target = self.tmp / "target"
        target.mkdir()
        marker = self.tmp / "marker"
        (target / "sitecustomize.py").write_text(
            f"with open({str(marker)!r}, 'a') as marker:\n    marker.write('ran\\n')\n",
            encoding="utf-8",
        )
        done = self.run_python(
            "import sys; print(sys.modules['sitecustomize'].__file__)", target
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(marker.read_text(), "ran\n")
        self.assertEqual(done.stdout.strip(), str(target / "sitecustomize.py"))

    def test_without_another_sitecustomize_the_hook_loads_alone(self):
        self.assertEqual(self.run_python("pass").returncode, 0)

    def test_an_uncaught_exception_is_a_crash_an_assertion_is_not(self):
        self.run_python("raise TypeError('x')")
        self.run_python("assert False")
        self.run_python("import sys; sys.exit(3)")
        self.assertEqual(self.crash_log.read_text(), "TypeError\n")

    def test_an_error_of_a_unittest_is_a_crash_a_failure_is_not(self):
        code = (
            "import unittest\n"
            "class T(unittest.TestCase):\n"
            "    def test_error(self): raise KeyError('x')\n"
            "    def test_failure(self): self.assertEqual(1, 2)\n"
            "unittest.main()\n"
        )
        self.run_python(code)
        self.assertEqual(self.crash_log.read_text(), "KeyError\n")


class Scanner(BackendCase):
    def test_the_scanner_accepts_the_records_and_prints_the_finding(self):
        for name in (
            "maintenance-scan.sh",
            "maintenance-scan-mutation.sh",
            "maintenance-mutation-python",
            "maintenance-scan-update-automation.sh",
        ):
            shutil.copy2(ASSETS / name, self.bin / name)
        self.mutants["calc.py"] = [
            mutant("assertion", "core/A"),
            mutant("crash", "core/C"),
            mutant("survive", "core/S"),
            mutant("assertion", "core/Bar", 5, *ANNOTATION_BAR),
        ]
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run([*git, "add", "-A"], cwd=self.repo, check=True)
        subprocess.run([*git, "commit", "-qm", "change"], cwd=self.repo, check=True)
        mutants = self.tmp / "mutants.json"
        mutants.write_text(json.dumps(self.mutants))
        env = {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "STUB_MUTANTS": str(mutants),
        }
        done = subprocess.run(
            [str(self.bin / "maintenance-scan.sh"), "mutation-survivors"],
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertRegex(
            done.stdout,
            r"\[mutation\] python: planned 4 \| assertion 1 \| crash 1 \| timeout 0 "
            r"\| tool-error 0 \| survived 1 \| filtered 1 \(annotation 1\)",
        )
        self.assertIn("[finding] python calc.py:2 core/S", done.stdout)
        self.assertIn("reproduce: uvx ", done.stdout)


if __name__ == "__main__":
    unittest.main()
