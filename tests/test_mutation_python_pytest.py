"""The Python backend under a real pytest, in a repo that turns warnings into errors (#333)."""

import shutil
import subprocess
import sys

from tests.test_mutation_python import BACKEND, BackendCase, mutant

# The version of the #333 reproduction; the cutoff keeps its dependencies reproducible.
PYTEST = "pytest==8.4.2"
UV_RUN = [
    "uv",
    "run",
    "--no-project",
    "--exclude-newer",
    "2026-11-17T00:00:00Z",
    "--python",
    sys.executable,
    "--with",
    PYTEST,
    "--",
    "python",
]


class StrictWarnings(BackendCase):
    def setUp(self):
        super().setUp()
        if shutil.which("uv") is None:
            self.skipTest("uv not on PATH")
        # The tests run without pytest; uv provides it, from its cache or the index.
        probe = subprocess.run(
            [*UV_RUN, "-c", "import pytest"], capture_output=True, check=False
        )
        if probe.returncode != 0:
            self.skipTest(f"uv cannot provide {PYTEST}")
        (self.repo / "pyproject.toml").write_text(
            '[tool.pytest.ini_options]\nfilterwarnings = ["error"]\n', encoding="utf-8"
        )

    def test_a_green_suite_is_a_green_baseline_and_crashes_are_still_logged(self):
        self.mutants["calc.py"] = [
            mutant("assertion", "core/A"),
            # Fails the import of calc, so pytest reports a collection error.
            mutant("crash", "core/C"),
        ]
        entry_point = self.tmp / "backend-under-pytest.py"
        entry_point.write_text(
            "import os, sys\n"
            f"command = {[*UV_RUN, str(BACKEND)]!r}\n"
            "os.execvp(command[0], command + sys.argv[1:])\n",
            encoding="utf-8",
        )
        records = self.records(300, "calc.py", entry_point=entry_point)
        self.assertIn("count assertion 1", records)
        self.assertIn("count crash 1", records)
