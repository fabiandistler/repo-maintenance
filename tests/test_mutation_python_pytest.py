"""The Python backend under a real pytest, in a repo that turns warnings into errors (#333).

Run: bash scripts/maintenance-baseline.sh, or with its pinned pytest directly:
uv run --no-project --python python3 --with pytest==8.4.2 -- \
    python3 -m unittest tests/test_mutation_python_pytest.py
"""

import importlib.util

from tests.test_mutation_python import BackendCase, mutant


class StrictWarnings(BackendCase):
    def setUp(self):
        super().setUp()
        # The baseline runs the unittests with its pinned pytest (PYTEST in
        # scripts/maintenance-baseline.sh); without it this test fails, not skips.
        if importlib.util.find_spec("pytest") is None:
            self.fail(
                "pytest is not importable: run the unittests through "
                "scripts/maintenance-baseline.sh, which provides its pinned pytest"
            )
        (self.repo / "pyproject.toml").write_text(
            '[tool.pytest.ini_options]\nfilterwarnings = ["error"]\n', encoding="utf-8"
        )

    def test_a_green_suite_is_a_green_baseline_and_crashes_are_still_logged(self):
        self.mutants["calc.py"] = [
            mutant("assertion", "core/A"),
            # Fails the import of calc, so pytest reports a collection error.
            mutant("crash", "core/C"),
        ]
        records = self.records(300, "calc.py")
        self.assertIn("count assertion 1", records)
        self.assertIn("count crash 1", records)
