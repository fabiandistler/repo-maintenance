"""The Python backend needs its sibling assets beside it (#338)."""

import shutil

from tests.test_mutation_python import ASSETS, BACKEND, BackendCase

SUITE = "maintenance_mutation_suite.py"
HOOK = "maintenance_mutation_hook.py"


class Install(BackendCase):
    def install(self, *siblings):
        for name in (BACKEND.name, *siblings):
            shutil.copy2(ASSETS / name, self.bin / name)
        return self.bin / BACKEND.name

    def test_a_missing_hook_module_is_blocked(self):
        done = self.run_backend(300, "calc.py", entry_point=self.install(SUITE))
        self.assertEqual(
            (done.returncode, done.stdout, done.stderr),
            (6, f"{HOOK} missing beside backend\n", ""),
        )

    def test_the_backend_runs_with_all_its_siblings(self):
        backend = self.install(SUITE, HOOK)
        done = self.run_backend(300, "calc.py", path=str(self.tmp), entry_point=backend)
        self.assertEqual((done.returncode, done.stdout), (6, "uvx not on PATH\n"))
