"""The plugin README's reference lists cover what the plugin ships, both ways (#255).

The README "Job catalog" table must name the template's jobs, and references/jobs.md must
have one heading per job, in catalog order. The "Plugin layout" block must name only paths
that exist, cover every tracked plugin file, and, for a references/ directory, name each
file in it. The scanner's job list in the layout must match the scanner's usage line.
A rename or a new file then fails here instead of leaving the README behind.

Run: python3 -m unittest tests/test_docs_coverage.py
"""

from __future__ import annotations

import re
import subprocess
import unittest

from tests.asset_support import PLUGIN, ROOT, TEMPLATE

README = PLUGIN / "README.md"
JOBS = PLUGIN / "skills/maintenance-run/references/jobs.md"
SCANNER = PLUGIN / "assets/maintenance-scan.sh"
# Plugin files the layout block does not list: the README itself and the plugin manifest,
# which the root README's layout covers.
NOT_IN_LAYOUT = ("README.md", ".claude-plugin/")
JOB_CELL = re.compile(r"^\|\s*(?:\d+\s*\|\s*)?`([a-z][a-z-]*)`\s*\|", re.MULTILINE)


def section(text: str, heading: str) -> str:
    match = re.search(
        rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL
    )
    if match is None:
        raise AssertionError(f"no '## {heading}' section")
    return match[1]


def table_jobs(text: str, heading: str) -> list[str]:
    return JOB_CELL.findall(section(text, heading))


def layout_rows() -> list[tuple[str, str]]:
    block = re.search(
        r"```\nplugins/repo-maintenance/\n(.*?)```",
        section(README.read_text(encoding="utf-8"), "Plugin layout"),
        re.DOTALL,
    )
    if block is None:
        raise AssertionError(
            "no plugins/repo-maintenance/ block under '## Plugin layout'"
        )
    rows = []
    for line in block[1].splitlines():
        path, _, description = line.strip().partition(" ")
        rows.append((path, description.strip()))
    return rows


def tracked_plugin_files() -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "--", str(PLUGIN.relative_to(ROOT))],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    prefix = f"{PLUGIN.relative_to(ROOT)}/"
    return [line.removeprefix(prefix) for line in out.splitlines()]


class JobCatalog(unittest.TestCase):
    def setUp(self):
        self.template = table_jobs(TEMPLATE.read_text(encoding="utf-8"), "Jobs")
        self.assertTrue(self.template, "no jobs in the template's '## Jobs' table")

    def test_readme_table_names_the_template_jobs(self):
        readme = table_jobs(README.read_text(encoding="utf-8"), "Job catalog")
        self.assertEqual(readme, self.template)

    def test_jobs_md_has_one_heading_per_template_job(self):
        headings = re.findall(
            r"^## (\d+) - ([a-z-]+) ", JOBS.read_text(encoding="utf-8"), re.MULTILINE
        )
        self.assertEqual(
            headings,
            [(str(n), job) for n, job in enumerate(self.template, start=1)],
        )


class PluginLayout(unittest.TestCase):
    def setUp(self):
        self.rows = layout_rows()
        self.paths = [path for path, _ in self.rows]

    def test_every_listed_path_exists(self):
        for path in self.paths:
            with self.subTest(path=path):
                self.assertTrue(
                    (PLUGIN / path).exists(), f"{path} is not in the plugin"
                )

    def test_every_tracked_file_is_listed(self):
        for name in tracked_plugin_files():
            if name.startswith(NOT_IN_LAYOUT):
                continue
            with self.subTest(file=name):
                self.assertTrue(
                    any(
                        name == path or (path.endswith("/") and name.startswith(path))
                        for path in self.paths
                    ),
                    f"{name} is not under any path of the README's 'Plugin layout'",
                )

    def test_references_rows_name_each_file(self):
        for path, description in self.rows:
            if not path.endswith("references/"):
                continue
            for file in sorted((PLUGIN / path).iterdir()):
                if file.is_file():
                    with self.subTest(file=f"{path}{file.name}"):
                        self.assertRegex(
                            description, rf"(?<![\w.-]){re.escape(file.name)}(?![\w-])"
                        )

    def test_scanner_row_names_the_scanner_jobs(self):
        usage = re.search(
            r"Usage: scripts/maintenance-scan\.sh <([a-z|-]+)>",
            SCANNER.read_text(encoding="utf-8"),
        )
        if usage is None:
            self.fail("no usage line in maintenance-scan.sh")
        description = dict(self.rows)["assets/maintenance-scan.sh"]
        listed = re.search(r"\(([a-z, -]+)\)", description)
        if listed is None:
            self.fail("no job list in the scanner's layout row")
        self.assertEqual(listed[1].split(", "), usage[1].split("|"))


if __name__ == "__main__":
    unittest.main()
