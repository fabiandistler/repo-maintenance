"""The baseline's py_compile check covers every Python script the plugin ships (#343).

A shipped Python script is any file directly under the plugin's `assets/` that ends in
`.py` or whose shebang names python, plus the `maintenance_assets/` package. Each must be
an argument of the `py_compile` check in `scripts/maintenance-baseline.sh`, and each
top-level script must be named in the baseline description in `MAINTENANCE.md`.

Run: python3 -m unittest tests/test_docs_baseline_compile.py
"""

from __future__ import annotations

import re
import shlex
import unittest

from tests.asset_support import PLUGIN, ROOT

ASSETS = PLUGIN / "assets"
BASELINE = ROOT / "scripts/maintenance-baseline.sh"
MAINTENANCE = ROOT / "MAINTENANCE.md"


def shipped_python_scripts() -> list[str]:
    names = []
    for path in sorted(ASSETS.iterdir()):
        if not path.is_file():
            continue
        if path.suffix == ".py":
            names.append(path.name)
            continue
        with path.open("rb") as handle:
            first = handle.readline()
        if first.startswith(b"#!") and b"python" in first:
            names.append(path.name)
    return names


def py_compile_args() -> list[str]:
    for line in BASELINE.read_text(encoding="utf-8").splitlines():
        if line.startswith('check "py_compile"'):
            return shlex.split(line)
    raise AssertionError("no py_compile check in scripts/maintenance-baseline.sh")


def baseline_description() -> str:
    text = MAINTENANCE.read_text(encoding="utf-8")
    match = re.search(r"^Eight checks:.*?(?=^zizmor )", text, re.MULTILINE | re.DOTALL)
    if match is None:
        raise AssertionError("no baseline description in MAINTENANCE.md")
    return match.group(0)


class BaselineCompileTest(unittest.TestCase):
    def test_finds_the_shipped_scripts(self) -> None:
        scripts = shipped_python_scripts()
        self.assertIn("maintenance-python-eol.py", scripts)
        self.assertIn("maintenance-mutation-python", scripts)
        self.assertNotIn("maintenance-mutation-bash", scripts)

    def test_py_compile_lists_every_shipped_script(self) -> None:
        args = py_compile_args()
        for name in shipped_python_scripts():
            with self.subTest(script=name):
                self.assertIn(f"$A/{name}", args)
        self.assertIn("$A/maintenance_assets/*.py", args)

    def test_description_lists_every_shipped_script(self) -> None:
        description = baseline_description()
        for name in shipped_python_scripts():
            with self.subTest(script=name):
                self.assertIn(f"`{name}`", description)
        self.assertIn("`maintenance_assets/`", description)


if __name__ == "__main__":
    unittest.main()
