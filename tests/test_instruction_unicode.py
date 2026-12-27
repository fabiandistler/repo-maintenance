"""Offline tests for plugins/repo-maintenance/assets/maintenance-instruction-unicode.py (#127).

Each test commits files to a throwaway Git repo and runs the script there, as the gate does.

Run: python3 -m unittest tests/test_instruction_unicode.py
"""

from __future__ import annotations

import shlex
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

from tests.test_gate_template import github_job

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = "plugins/repo-maintenance/assets/maintenance-instruction-unicode.py"
SCRIPT = ROOT / SCRIPT_PATH
# This repo's own gate, not the shipped template.
REPO_GATE = ROOT / ".github/workflows/maintenance-gate.yml"
# This repo's instruction files outside the default instruction paths, named with --include
# in its gate: the routine prompts every routine run loads (#138) and the plugin's agent file.
GATE_INCLUDES = (
    "docs/agents/weekly-maintenance-routine.md",
    "docs/agents/target-repo-maintenance-routine.md",
    "plugins/repo-maintenance/agents/job-runner.md",
)
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]


def run_script(
    cwd: Path | str, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


class RepoCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)  # nosec B603 B607

    def track(self, path: str, content: str | bytes) -> None:
        """Write PATH and add it to the index."""
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            content = content.encode("utf-8")
        target.write_bytes(content)
        subprocess.run([*GIT, "add", path], cwd=self.repo, check=True)  # nosec B603

    def check(self) -> subprocess.CompletedProcess[str]:
        return run_script(self.repo)

    def assert_findings(self, *lines: str) -> None:
        proc = self.check()
        self.assertEqual(proc.stderr.splitlines(), list(lines))
        self.assertEqual(proc.returncode, 1 if lines else 0, proc.stderr)


class Characters(RepoCase):
    def test_zero_width_space_in_agents_md_names_file_line_and_column(self):
        self.track("AGENTS.md", "# Rules\nBe\u200b nice.\n")
        self.assert_findings("AGENTS.md:2:3: U+200B ZERO WIDTH SPACE")

    def test_every_always_blocked_character_is_reported(self):
        # The list from #127, written out independently of the script's table.
        spans = [
            (0x00AD, 0x00AD), (0x115F, 0x1160), (0x180E, 0x180E), (0x3164, 0x3164),
            (0x200B, 0x200C), (0x200E, 0x200F), (0x202A, 0x202E), (0x2060, 0x2064),
            (0x2066, 0x2069), (0xFE00, 0xFE0D), (0xE0100, 0xE01EF), (0xE0000, 0xE007F),
        ]  # fmt: skip
        code_points = [cp for lo, hi in spans for cp in range(lo, hi + 1)]
        self.track("CLAUDE.md", "".join(f"x{chr(cp)}\n" for cp in code_points))
        proc = self.check()
        self.assertEqual(proc.returncode, 1)
        reported = [line.split(": ")[1].split()[0] for line in proc.stderr.splitlines()]
        self.assertEqual(reported, [f"U+{cp:04X}" for cp in code_points])

    def test_an_unassigned_tag_code_point_is_reported_without_a_name(self):
        self.track("AGENTS.md", "x\U000e0000\n")
        self.assert_findings("AGENTS.md:1:2: U+E0000")

    def test_line_and_column_count_code_points_and_newlines_only(self):
        # U+2028 and form feed are not line breaks for git or an editor's line numbers.
        self.track("AGENTS.md", "\u00e9\U0001f600\u2028\x0c\u200b\n")
        self.assert_findings("AGENTS.md:1:5: U+200B ZERO WIDTH SPACE")

    def test_byte_order_mark_is_allowed_only_as_the_first_code_point(self):
        self.track("AGENTS.md", "\ufeff# Rules\nok\n")
        self.track("CLAUDE.md", "# Rules\n\ufeffok\n")
        self.assert_findings("CLAUDE.md:2:1: U+FEFF ZERO WIDTH NO-BREAK SPACE")

    def test_england_flag_tag_sequence_fails(self):
        self.track(
            "AGENTS.md",
            "\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f\n",
        )
        proc = self.check()
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(len(proc.stderr.splitlines()), 6)
        self.assertIn("AGENTS.md:1:2: U+E0067 TAG LATIN SMALL LETTER G", proc.stderr)


class Emoji(RepoCase):
    def test_emoji_sequences_pass(self):
        sequences = {
            "technologist": "\U0001f469\u200d\U0001f4bb",
            "right arrow": "\u27a1\ufe0f",
            "double exclamation": "\u203c\ufe0f",
            "keycap one": "1\ufe0f\u20e3",
            "text-style heart": "\u2764\ufe0e",
            "rainbow flag (U+FE0F left of the joiner)": "\U0001f3f3\ufe0f\u200d\U0001f308",
            "skin tone left of the joiner": "\U0001f9d1\U0001f3fd\u200d\U0001f4bb",
            "woman running, medium skin": "\U0001f3c3\U0001f3fd\u200d\u2640\ufe0f",
        }  # fmt: skip
        self.track(
            "skills/x/SKILL.md", "".join(f"{s} {n}\n" for n, s in sequences.items())
        )
        self.assert_findings()

    def test_joiner_between_letters_fails(self):
        self.track("SKILL.md", "ab\u200dcd\n")
        self.assert_findings("SKILL.md:1:3: U+200D ZERO WIDTH JOINER")

    def test_joiner_needs_an_emoji_on_both_sides(self):
        self.track(
            "SKILL.md", "\U0001f469\u200dx\nx\u200d\U0001f4bb\n\U0001f469\u200d\n"
        )
        self.assert_findings(
            "SKILL.md:1:2: U+200D ZERO WIDTH JOINER",
            "SKILL.md:2:2: U+200D ZERO WIDTH JOINER",
            "SKILL.md:3:2: U+200D ZERO WIDTH JOINER",
        )

    def test_variation_selector_after_a_letter_fails(self):
        self.track("SKILL.md", "a\ufe0f b\ufe0e\n\u27a1\ufe0f\ufe0f\n")
        self.assert_findings(
            "SKILL.md:1:2: U+FE0F VARIATION SELECTOR-16",
            "SKILL.md:1:5: U+FE0E VARIATION SELECTOR-15",
            "SKILL.md:2:3: U+FE0F VARIATION SELECTOR-16",
        )


class InstructionFiles(RepoCase):
    def test_every_instruction_file_location_is_checked(self):
        paths = [
            "AGENTS.md",
            "pkg/sub/AGENTS.md",
            "CLAUDE.md",
            "docs/CLAUDE.md",
            "skills/x/SKILL.md",
            ".mcp.json",
            ".github/copilot-instructions.md",
            ".claude/settings.json",
            ".claude/commands/go.md",
            ".claude/agents/a.yaml",
            "instructions/on-demand/70.md",
            "instructions/notes.txt",
            ".cursor/rules/style.mdc",
            ".cursor/rules/x.yml",
        ]
        for path in paths:
            self.track(path, "a\u200bb\n")
        self.assert_findings(
            *(f"{p}:1:2: U+200B ZERO WIDTH SPACE" for p in sorted(paths))
        )

    def test_a_source_file_is_not_an_instruction_file(self):
        self.track("src/app.py", "x = 'a\u200bb'\n")
        self.track("README.md", "a\u200bb\n")
        self.track("docs/instructions/AGENT.md", "a\u200bb\n")
        self.assert_findings()

    def test_a_run_from_a_subdirectory_checks_the_whole_repo(self):
        self.track("AGENTS.md", "a\u200bb\n")
        self.track("sub/.claude/x.md", "a\u200bb\n")
        proc = run_script(self.repo / "sub")
        self.assertEqual(
            proc.stderr.splitlines(), ["AGENTS.md:1:2: U+200B ZERO WIDTH SPACE"]
        )
        self.assertEqual(proc.returncode, 1)

    def test_a_tracked_file_that_cannot_be_read_fails_and_is_named(self):
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude/broken.md").symlink_to("missing.md")
        subprocess.run([*GIT, "add", ".claude/broken.md"], cwd=self.repo, check=True)  # nosec B603
        self.track("AGENTS.md", "a\u200bb\n")
        self.assert_findings(
            ".claude/broken.md: not readable (No such file or directory)",
            "AGENTS.md:1:2: U+200B ZERO WIDTH SPACE",
        )

    def test_an_untracked_instruction_file_is_not_checked(self):
        (self.repo / "AGENTS.md").write_text("a\u200bb\n", encoding="utf-8")
        self.assert_findings()

    def test_a_binary_under_dot_claude_is_not_read(self):
        self.track(".claude/logo.png", b"\x89PNG\r\n\x1a\n\xff\xfe\x00")
        self.track(".claude/script.sh", b"\xff\xfe")
        self.assert_findings()

    def test_a_non_utf8_markdown_file_fails_and_is_named(self):
        self.track(".claude/commands/old.md", "ok\nJ\u00f6rg\n".encode("latin-1"))
        self.assert_findings(".claude/commands/old.md:2: not valid UTF-8 (byte 0xF6)")


class SkillFolderFiles(RepoCase):
    """Files a skill loads after its SKILL.md: references, templates, JSON (#461)."""

    def test_a_reference_file_of_a_skill_names_file_line_and_column(self):
        self.track("skills/x/SKILL.md", "ok\n")
        self.track("skills/x/references/a.md", "# Ref\nSee\u200b this.\n")
        self.assert_findings("skills/x/references/a.md:2:4: U+200B ZERO WIDTH SPACE")

    def test_every_text_suffix_in_and_below_a_skill_folder_is_checked(self):
        self.track("plugins/p/skills/x/SKILL.md", "ok\n")
        paths = [
            "plugins/p/skills/x/template.md",
            "plugins/p/skills/x/rules.mdc",
            "plugins/p/skills/x/references/notes.txt",
            "plugins/p/skills/x/references/deep/data.json",
            "plugins/p/skills/x/assets/a.yaml",
            "plugins/p/skills/x/assets/b.yml",
        ]
        for path in paths:
            self.track(path, "a\u200bb\n")
        self.assert_findings(
            *(f"{p}:1:2: U+200B ZERO WIDTH SPACE" for p in sorted(paths))
        )

    def test_a_file_outside_any_skill_folder_is_not_checked(self):
        self.track("skills/x/SKILL.md", "ok\n")
        self.track("docs/a.md", "a\u200bb\n")
        self.track("skills/y/references/a.md", "a\u200bb\n")
        self.track("skills/a.md", "a\u200bb\n")
        self.assert_findings()

    def test_an_untracked_skill_md_does_not_make_a_skill_folder(self):
        (self.repo / "skills/x").mkdir(parents=True)
        (self.repo / "skills/x/SKILL.md").write_text("ok\n", encoding="utf-8")
        self.track("skills/x/references/a.md", "a\u200bb\n")
        self.assert_findings()

    def test_a_skill_md_in_the_root_adds_only_references(self):
        self.track("SKILL.md", "ok\n")
        self.track("docs/a.md", "a\u200bb\n")
        self.track("notes.txt", "a\u200bb\n")
        self.track("references/a.md", "a\u200bb\n")
        self.assert_findings("references/a.md:1:2: U+200B ZERO WIDTH SPACE")

    def test_a_script_in_a_skill_folder_is_not_read(self):
        self.track("skills/x/SKILL.md", "ok\n")
        self.track("skills/x/scripts/a.py", "x = 'a\u200bb'\n")
        self.track("skills/x/scripts/run.sh", b"\xff\xfe")
        self.assert_findings()


class IncludedFiles(RepoCase):
    """--include FILE: a repo names a file of its own that agents load as instructions."""

    def test_an_included_file_is_checked_like_an_instruction_file(self):
        self.track("docs/agents/routine.md", "# Prompt\nRun\u200b it.\n")
        proc = run_script(self.repo, "--include", "docs/agents/routine.md")
        self.assertEqual(
            proc.stderr.splitlines(),
            ["docs/agents/routine.md:2:4: U+200B ZERO WIDTH SPACE"],
        )
        self.assertEqual(proc.returncode, 1)

    def test_an_included_file_that_is_not_tracked_fails_and_is_named(self):
        # A moved or renamed file must not drop out of the check unnoticed.
        self.track("AGENTS.md", "ok\n")
        (self.repo / "untracked.md").write_text("ok\n", encoding="utf-8")
        proc = run_script(
            self.repo, "--include", "docs/old.md", "--include", "untracked.md"
        )
        self.assertEqual(
            proc.stderr.splitlines(),
            ["docs/old.md: not a tracked file", "untracked.md: not a tracked file"],
        )
        self.assertEqual(proc.returncode, 1)


def repo_gate_arguments() -> list[str]:
    """The arguments this repo's `instruction-unicode` job passes to the script."""
    job = github_job(REPO_GATE.read_text(encoding="utf-8"), "instruction-unicode")
    command = shlex.split(job.partition("run:")[2].removeprefix(" >-"))
    if command[:2] != ["python3", SCRIPT_PATH]:
        raise AssertionError(
            f"instruction-unicode does not run {SCRIPT_PATH}: {command}"
        )
    return command[2:]


class IncludedInstructionFilesInThisRepo(RepoCase):
    def test_this_repos_gate_fails_on_an_invisible_character_in_an_included_file(self):
        self.track("AGENTS.md", "ok\n")
        for path in GATE_INCLUDES:
            self.track(path, "## Prompt\nRun\u200b it.\n")
        proc = run_script(self.repo, *repo_gate_arguments())
        self.assertEqual(
            proc.stderr.splitlines(),
            [f"{path}:2:4: U+200B ZERO WIDTH SPACE" for path in sorted(GATE_INCLUDES)],
        )
        self.assertEqual(proc.returncode, 1)


class ExitCodes(unittest.TestCase):
    def test_outside_a_git_work_tree_is_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_script(tmp).returncode, 3)

    def test_without_git_on_path_is_a_missing_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_script(tmp, env={"PATH": tmp}).returncode, 6)

    def test_an_argument_is_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_script(tmp, "AGENTS.md").returncode, 2)


if __name__ == "__main__":
    unittest.main()
