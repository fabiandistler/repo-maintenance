"""The plugin README's reference lists cover what the plugin ships, both ways (#255).

The README "Job catalog" table must name the template's jobs, and references/jobs.md must
have one heading per job, in catalog order, with the scanner, output and cooldown of its
template row. The "Plugin layout" block must name only paths
that exist, cover every tracked plugin file, and, for a references/ directory, name each
file in it. The scanner's job list in the layout must match the scanner's usage line.
The quick start's first-run list must name each asset the bootstrap copies, and name no
scripts/ file the asset list does not ship. The ad-hoc-job skill's mode table must have
exactly one row per job heading of references/jobs.md (#310), the job-runner agent must
define each of its diff scopes, its steps must name each repo-mode marker that `all`
selects by, every job must have one open question for the job list (#314), and its
issue-filing section must name a maintenance-run
step heading that exists, since it files by reference to that step (#315). A rename or a
new file then fails here instead of leaving the README behind.

Run: python3 -m unittest tests/test_docs_coverage.py
"""

from __future__ import annotations

import re
import subprocess
import unittest

from tests.asset_support import (
    JOB_RUNNER,
    PLUGIN,
    ROOT,
    SKILL,
    TEMPLATE,
    asset_list,
    catalog,
)

README = PLUGIN / "README.md"
JOBS = PLUGIN / "skills/maintenance-run/references/jobs.md"
AD_HOC_SKILL = PLUGIN / "skills/ad-hoc-job/SKILL.md"
SCANNER = PLUGIN / "assets/maintenance-scan.sh"
# Plugin files the layout block does not list: the README itself and the plugin manifest,
# which the root README's layout covers.
NOT_IN_LAYOUT = ("README.md", ".claude-plugin/")
JOB_CELL = re.compile(r"^\|\s*(?:\d+\s*\|\s*)?`([a-z][a-z-]*)`\s*\|", re.MULTILINE)
# A job's heading in references/jobs.md: number, name, scanner, output, cooldown.
JOB_HEADING = re.compile(
    r"^## (\d+) - ([a-z-]+)  \(scanner: (\w+), output: ([\w ]+), cooldown (\w+)\)$",
    re.MULTILINE,
)


def section(text: str, heading: str) -> str:
    match = re.search(
        rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL
    )
    if match is None:
        raise AssertionError(f"no '## {heading}' section")
    return match[1]


def table_jobs(text: str, heading: str) -> list[str]:
    return JOB_CELL.findall(section(text, heading))


def mode_cells(skill: str, column: str) -> dict[str, str]:
    """The ad-hoc-job mode table's COLUMN as job -> cell."""
    rows = [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in section(skill, "Modes").splitlines()
        if line.startswith("|")
    ]
    header, _rule, *body = rows
    index = header.index(column)
    return {row[0].strip("`"): row[index] for row in body}


def job_entries(jobs: str) -> dict[str, str]:
    """references/jobs.md as job -> the entry body up to the next heading."""
    entries = {}
    for heading in JOB_HEADING.finditer(jobs):
        body = jobs[heading.end() :]
        end = re.search(r"^## ", body, re.MULTILINE)
        entries[heading[2]] = body[: end.start()] if end else body
    return entries


def bootstrap_list() -> str:
    match = re.search(
        r"^\*\*First run \(bootstrap\)\.\*\*(.*?)^\*\*Every later run\*\*",
        README.read_text(encoding="utf-8"),
        re.MULTILINE | re.DOTALL,
    )
    if match is None:
        raise AssertionError("no first-run list in the README quick start")
    return match[1]


def readme_name(target: str) -> str:
    """The name the first-run list uses for an asset: a workflow by its name, as the
    README's other sections do, anything else by its target path."""
    workflow = re.fullmatch(r"\.github/workflows/([\w-]+)\.yml", target)
    return workflow[1] if workflow else target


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
        # Number and name in catalog order, then scanner, output (in any case) and
        # cooldown as the template's row states them.
        headings = [
            (number, job, scanner, output.lower(), cooldown)
            for number, job, scanner, output, cooldown in JOB_HEADING.findall(
                JOBS.read_text(encoding="utf-8")
            )
        ]
        rows = catalog.template_catalog(asset_list.Plugin(PLUGIN, None)).rows
        expected = []
        for n, job in enumerate(self.template, start=1):
            scanner, output, cooldown = rows[job].fields
            expected.append((str(n), job, scanner, output.lower(), cooldown))
        self.assertEqual(headings, expected)


class AdHocSkill(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = AD_HOC_SKILL.read_text(encoding="utf-8")
        cls.jobs = job_entries(JOBS.read_text(encoding="utf-8"))

    def test_mode_table_has_one_row_per_job_heading(self):
        self.assertTrue(self.jobs, "no job headings in references/jobs.md")
        rows = table_jobs(self.skill, "Modes")
        self.assertEqual(sorted(rows), sorted(self.jobs))

    def test_job_runner_defines_every_diff_scope(self):
        # The skill passes the Diff mode cell verbatim; the agent must know what it means.
        scopes = set(mode_cells(self.skill, "Diff mode").values()) - {"no"}
        self.assertTrue(scopes, "no diff scopes in the ad-hoc-job mode table")
        defined = re.findall(
            r"^- `([^`]+)`",
            section(JOB_RUNNER.read_text(encoding="utf-8"), "Diff mode"),
            re.MULTILINE,
        )
        self.assertEqual(sorted(scopes), sorted(defined))

    def test_steps_define_every_repo_mode_marker(self):
        # `all` in repo mode selects rows by their Repo mode cell; a cell other than
        # `yes` is a marker the expansion must name, or `all` handles that job by guess.
        markers = set(mode_cells(self.skill, "Repo mode").values()) - {"yes"}
        self.assertTrue(markers, "no repo-mode markers in the ad-hoc-job mode table")
        steps = section(self.skill, "Steps")
        for marker in sorted(markers):
            with self.subTest(marker=marker):
                self.assertIn(marker, steps)

    def test_every_job_has_one_open_question(self):
        # The job list with no arguments shows each job's open question from its entry
        # in references/jobs.md, or from a reference the entry links to.
        self.assertTrue(self.jobs, "no job entries in references/jobs.md")
        for job, body in self.jobs.items():
            linked = [
                (JOBS.parent / name).read_text(encoding="utf-8")
                for name in re.findall(r"\]\(([\w-]+\.md)\)", body)
            ]
            questions = re.findall(
                r"^\*\*Open question:\*\*", "\n".join([body, *linked]), re.MULTILINE
            )
            with self.subTest(job=job):
                self.assertEqual(len(questions), 1)

    def test_issue_section_names_an_existing_run_step(self):
        steps = re.findall(
            r"`(Step \d+ - [^`]+)`", section(self.skill, "Issues on request")
        )
        self.assertTrue(steps, "the issue section names no maintenance-run step")
        headings = re.findall(
            r"^## (.+)$", SKILL.read_text(encoding="utf-8"), re.MULTILINE
        )
        for step in steps:
            with self.subTest(step=step):
                self.assertIn(step, headings)


class BootstrapList(unittest.TestCase):
    def setUp(self):
        self.text = bootstrap_list()
        self.assets = (asset_list.CATALOG, *asset_list.ASSETS)

    def test_every_asset_is_named(self):
        for asset in self.assets:
            name = readme_name(asset.target)
            with self.subTest(target=asset.target):
                self.assertTrue(
                    f"`{name}`" in self.text, f"the first-run list does not name {name}"
                )

    def test_every_named_script_is_an_asset(self):
        targets = {asset.target for asset in self.assets}
        for script in re.findall(r"`(scripts/[^`]+)`", self.text):
            with self.subTest(script=script):
                self.assertTrue(
                    script in targets, f"{script} is not a target in the asset list"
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
