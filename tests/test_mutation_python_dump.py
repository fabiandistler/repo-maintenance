"""Contract tests for the Python backend's Cosmic Ray dump handling."""

from tests.test_mutation_python import BackendCase, mutant


class DumpOutput(BackendCase):
    def test_malformed_dump_fails_the_sanity_check(self):
        self.mutants["calc.py"] = [mutant("survive", "core/S")]
        for dump in (
            "invalid JSON",
            "[]",
            '[{"mutations": []},null]',
            (
                '[{"mutations": [{"operator_name": "core/S", "occurrence": 0, '
                '"start_pos": [2], "end_pos": [2, 12]}]},null]'
            ),
        ):
            with self.subTest(dump=dump):
                self.env["STUB_DUMP_OUTPUT"] = dump
                done = self.run_backend(300, "calc.py")
                self.assertEqual(
                    (done.returncode, done.stdout, done.stderr),
                    (11, "malformed cosmic-ray dump output\n", ""),
                )
