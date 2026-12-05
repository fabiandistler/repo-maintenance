"""Script calls in the docs use sub-commands and flags the script's --help lists (#255).

Every shell block (bash, sh, shell, console or text) and inline code span in the repo's
Markdown that calls one of the plugin's scripts, or the baseline script, is checked: a
verb script's sub-command must be one of its verbs and each flag must be in that verb's
--help; a scanner job must be in the scanner's usage line; any other script's flags must
be in its --help. Placeholders (`<job>`) and shell expansions are skipped. A renamed or
removed flag then fails here instead of leaving an agent a command that exits 2.

Run: python3 -m unittest tests/test_docs_examples.py
"""

from __future__ import annotations

import functools
import re
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

from tests.asset_support import PLUGIN, ROOT

REFERENCES = PLUGIN / "skills/maintenance-run/references"
HOOKS = PLUGIN / "skills/prek-hooks/references"
# Scripts whose first argument is a sub-command with flags of its own.
VERB_SCRIPTS = {
    "maintenance-assets.py": PLUGIN / "assets/maintenance-assets.py",
    "maintenance-runs.py": PLUGIN / "assets/maintenance-runs.py",
}
SCANNER = PLUGIN / "assets/maintenance-scan.sh"
FLAG_SCRIPTS = {
    "maintenance-instruction-unicode.py": PLUGIN
    / "assets/maintenance-instruction-unicode.py",
    "setup-hooks.sh": HOOKS / "setup-hooks.sh",
    "check-file-tokens.sh": HOOKS / "check-file-tokens.sh",
    "setup-dependabot.sh": REFERENCES / "setup-dependabot.sh",
    "sync-default-branch.sh": REFERENCES / "sync-default-branch.sh",
    "fix-artipacked.sh": REFERENCES / "fix-artipacked.sh",
    "maintenance-baseline.sh": ROOT / "scripts/maintenance-baseline.sh",
}
# Fenced blocks may be indented under a list item.
SHELL_BLOCK = re.compile(
    r"^[ \t]*```(?:bash|sh|shell|console|text)\n(.*?)^[ \t]*```",
    re.MULTILINE | re.DOTALL,
)
ANY_BLOCK = re.compile(r"^[ \t]*```.*?^[ \t]*```", re.MULTILINE | re.DOTALL)
# A code span may wrap onto the next line, never across a paragraph.
CODE_SPAN = re.compile(r"`((?:[^`\n]|\n(?!\s*\n))+)`")
CALL = re.compile(
    r"(?<![\w.-])("
    + "|".join(map(re.escape, [*VERB_SCRIPTS, SCANNER.name, *FLAG_SCRIPTS]))
    + r")[\"']?(?![\w.-])(.*)"
)
# The end of the command: a pipe, a list operator or a redirection.
COMMAND_END = re.compile(r"^(?:\||\|\||&&|;|\d?>.*|>.*|\))$")


def doc_files() -> list[Path]:
    out = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "--", "*.md"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    # Run records and reports quote past runs; the vendored Bats docs are not ours.
    return [
        ROOT / name
        for name in out.splitlines()
        if not name.startswith(("maintenance/", "test/bats/"))
    ]


def code_lines(text: str) -> list[str]:
    """The lines of shell blocks, with continuations joined, and the inline code spans."""
    lines = []
    for block in SHELL_BLOCK.findall(text):
        lines.extend(re.sub(r"\\\n\s*", " ", block).splitlines())
    lines.extend(
        re.sub(r"\s*\n\s*", " ", span)
        for span in CODE_SPAN.findall(ANY_BLOCK.sub("", text))
    )
    return lines


def calls(path: Path) -> list[tuple[str, list[str]]]:
    """Each script call in a doc file: the script name and its arguments."""
    found = []
    for line in code_lines(path.read_text(encoding="utf-8")):
        for match in CALL.finditer(line):
            # A text block can hold prose whose code spans end the command.
            command = match[2].split("`", 1)[0]
            try:
                tokens = shlex.split(command)
            except ValueError:
                tokens = command.split()
            args = []
            for token in tokens:
                if COMMAND_END.match(token):
                    break
                args.append(token)
            found.append((match[1], args))
    return found


@functools.cache
def help_text(script: Path, *verb: str) -> str:
    command = [str(script), *verb, "--help"]
    if script.suffix == ".py":
        command.insert(0, sys.executable)
    return subprocess.run(
        command, capture_output=True, text=True, check=True, cwd=ROOT
    ).stdout


def verbs(script: Path) -> list[str]:
    """The sub-commands argparse lists under VERB in the script's --help."""
    match = re.search(r"^  VERB\n((?:     *\S.*\n)+)", help_text(script), re.MULTILINE)
    if match is None:
        raise AssertionError(f"no verb list in the --help of {script.name}")
    # A long description wraps onto lines indented deeper than the verbs.
    return re.findall(r"^    (\S+)", match[1], re.MULTILINE)


def scanner_jobs() -> list[str]:
    match = re.search(r"Usage: \S+ <([a-z|-]+)>", help_text(SCANNER))
    if match is None:
        raise AssertionError("no usage line in the scanner's --help")
    return match[1].split("|")


def is_placeholder(token: str) -> bool:
    return token.startswith(("<", "$", '"$')) or token == "..."


def flags(args: list[str]) -> list[str]:
    # `[--report <file>]` marks an optional flag.
    options = (arg.lstrip("[").rstrip("]") for arg in args)
    return [arg.split("=", 1)[0] for arg in options if arg.startswith("--")]


def has_flag(help_: str, flag: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", help_) is not None


class ScriptCalls(unittest.TestCase):
    def setUp(self):
        self.calls = [(path, *call) for path in doc_files() for call in calls(path)]
        self.assertTrue(self.calls, "no script calls found in the docs")

    def test_verb_script_calls(self):
        for path, name, args in self.calls:
            if name not in VERB_SCRIPTS or not args or is_placeholder(args[0]):
                continue
            script = VERB_SCRIPTS[name]
            where = f"{path.relative_to(ROOT)}: {name} {' '.join(args)}"
            with self.subTest(call=where):
                verb = args[0]
                self.assertIn(verb, verbs(script), f"{where}: no verb {verb}")
                for flag in flags(args[1:]):
                    self.assertTrue(
                        has_flag(help_text(script, verb), flag),
                        f"{where}: {flag} is not in `{name} {verb} --help`",
                    )

    def test_scanner_calls(self):
        for path, name, args in self.calls:
            if name != SCANNER.name or not args or is_placeholder(args[0]):
                continue
            where = f"{path.relative_to(ROOT)}: {name} {' '.join(args)}"
            with self.subTest(call=where):
                self.assertIn(args[0], scanner_jobs(), f"{where}: no job {args[0]}")

    def test_flag_script_calls(self):
        for path, name, args in self.calls:
            if name not in FLAG_SCRIPTS:
                continue
            where = f"{path.relative_to(ROOT)}: {name} {' '.join(args)}"
            for flag in flags(args):
                with self.subTest(call=where, flag=flag):
                    self.assertTrue(
                        has_flag(help_text(FLAG_SCRIPTS[name]), flag),
                        f"{where}: {flag} is not in `{name} --help`",
                    )


if __name__ == "__main__":
    unittest.main()
