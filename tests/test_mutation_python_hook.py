"""Offline tests for the Python mutation backend's crash hooks."""

import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ASSETS = Path(__file__).resolve().parents[1] / "plugins/repo-maintenance/assets"
BACKEND = ASSETS / "maintenance-mutation-python"


def load_backend():
    loader = importlib.machinery.SourceFileLoader(
        "maintenance_mutation_python", str(BACKEND)
    )
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(ASSETS), *sys.path]):
        loader.exec_module(module)
    return module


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
