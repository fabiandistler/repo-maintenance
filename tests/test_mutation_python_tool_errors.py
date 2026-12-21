"""The Python mutation backend's tool errors: counted, and explained on stderr (#442)."""

import unittest

from tests.test_mutation_python import BackendCase, mutant


class ToolErrors(BackendCase):
    def test_unexpected_tool_result_shapes_are_tool_errors(self):
        self.mutants["calc.py"] = [
            mutant("non-object-result", "core/List"),
            mutant("missing-result-keys", "core/MissingKeys"),
            mutant("wrong-diff-type", "core/WrongDiff"),
            mutant("assertion", "core/Z"),
        ]
        records = self.records(300, "calc.py")
        self.assertIn("count tool-error 3", records)
        self.assertIn("count assertion 1", records)

    def test_a_tool_error_prints_the_mutant_and_cosmic_rays_stderr(self):
        # The count alone does not say why cosmic-ray failed.
        self.mutants["calc.py"] = [
            mutant("assertion", "core/A"),
            mutant("tool-failure", "core/Broken"),
        ]
        done = self.run_backend(300, "calc.py")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("count tool-error 1", done.stdout.splitlines())
        self.assertIn(
            "tool-error calc.py core/Broken occurrence 1: "
            "exit 1, no cosmic-ray result on stdout\n"
            "SIMULATED: cosmic-ray worker failed to import the module\n",
            done.stderr,
        )
        self.assertNotIn("core/A", done.stderr)

    def test_every_tool_error_kind_names_its_mutant_on_stderr(self):
        self.mutants["calc.py"] = [
            mutant("non-object-result", "core/List"),
            mutant("wrong-diff-type", "core/WrongDiff"),
            mutant("incompetent", "core/Incompetent"),
        ]
        done = self.run_backend(300, "calc.py")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("count tool-error 3", done.stdout.splitlines())
        expected = [
            (
                "tool-error calc.py core/List occurrence 0: "
                "exit 0, no cosmic-ray result on stdout"
            ),
            (
                "tool-error calc.py core/WrongDiff occurrence 1: "
                "cosmic-ray result has a non-string diff"
            ),
            (
                "tool-error calc.py core/Incompetent occurrence 2: "
                "worker outcome exception, test outcome incompetent"
            ),
        ]
        for line in expected:
            self.assertIn(line + "\n(cosmic-ray wrote no stderr)\n", done.stderr)


if __name__ == "__main__":
    unittest.main()
