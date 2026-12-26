# CI gates and reports: details

The four layers and what each decides are in the plugin README,
[The dividing line](../README.md#the-dividing-line-ci-gate-scanner-or-agent). This page holds
the details of each gate and report.

`security-footguns` moved entirely into the CI gate. `dead-code` was narrowed to
`dead-exports`, the part no linter can judge across the package boundary.

The instruction-unicode check (GitHub step `invisible characters in instruction files`) reads
every tracked instruction file (`AGENTS.md`, `CLAUDE.md`, `SKILL.md`, `.claude/`, ...) and fails on invisible characters: zero-width, bidirectional and tag
characters that can carry text a reviewer does not see in a diff. Emoji joiners and variation
selectors pass only inside an emoji. Both gates call `assets/maintenance-instruction-unicode.py`,
so which files and characters count is decided there alone; its `--help` lists them. Readable
but malicious text still needs review. A repo whose agents load an instruction file outside
those paths, such as a routine prompt under `docs/`, adds it to its own gate's call with
`--include FILE`; an included file that is not tracked fails the check, so moving it needs the
same edit. The shipped gates pass no `--include`, so a target repo's check is unchanged.

The ruff step has no `--select`: that would replace ruff's default rule set (blind
`except Exception` as `BLE001`, blocking calls in `async def` as `ASYNC2xx`) and the repo's own
config. The `S` rules stay with bandit, because a CLI `--extend-select S` would override a
repo's own ignores such as `S101` in tests.

Newly added dependencies get their own report workflow, `maintenance-new-deps`. Agents invent
package names, and a name someone registered after the fact ("slopsquatting") passes every
advisory scan because it has no advisory yet. The workflow looks each new direct dependency up
on PyPI or CRAN and warns when it is missing, younger than 90 days, or has fewer than three
releases. It never fails the PR: whether a young package is legitimate is judgment.

`deps-audit` is split the same way. For uv projects the scan runs in CI
(`maintenance-deps-audit`): it blocks a PR that touches `uv.lock` or `pyproject.toml`, and a
weekly scheduled run only reports. Advisories keep arriving for an unchanged lockfile, so a
blocking scan on every PR would turn red for reasons the author did not cause. The catalog
job triages that weekly report.

Dependency licenses get their own gate, `maintenance-licenses`, for uv projects. A GPL or AGPL
runtime dependency, direct or transitive, can put the whole codebase under copyleft terms, and no
advisory scan sees it. On a PR that touches `pyproject.toml` or `uv.lock` it installs the
locked runtime dependencies (no dependency groups, no extras) and runs `license-audit` with the
policy `weak-copyleft`: GPL and AGPL fail, LGPL, MPL and permissive licenses pass. A license the
tool cannot classify, such as a free-text license string that is no SPDX identifier, is listed
in the job summary and does not fail the job, so read that list. The check covers the whole
dependency tree, so a GPL dependency that is already there fails the next PR that touches
either file. Exceptions and classifications go in the repo's `[tool.license-audit]` table
(`ignored-packages`, `overrides`, `license-classifications`). It has no scheduled run: a locked version's license does not change.

The same job then runs `deptry` inside the environment it installed, so deptry knows which
modules each installed package provides. It fails the PR when the runtime code imports a
package the project does not declare (DEP001, or DEP004 for a dev-only dependency) or when the
project declares a runtime dependency its code never imports (DEP002, or DEP005 for a
standard-library module). A transitive import (DEP003) is a warning annotation, not a failure.
deptry skips `tests/` and `.venv` by default. A false positive, such as a dynamic import, a
plugin entry point or the module of an extra (extras are not installed), is silenced in the
repo's `[tool.deptry]` table: `per_rule_ignores` for one finding, `package_module_name_map`
for a package whose module name differs. The gate passes no deptry option that would
override that table; do not weaken the gate instead.

A repo bootstrapped before the deptry step gets it at its next plugin update, and its next PR
that touches `pyproject.toml` or `uv.lock` (a Dependabot lockfile bump too) fails on any finding
that is already there. Before updating, run the bootstrap's deptry command
(`references/bootstrap.md`) in that repo, then declare or remove each DEP001, DEP002, DEP004 and
DEP005 dependency, or add a `per_rule_ignores` / `package_module_name_map` entry for a false
positive, such as a runtime dependency used only as a CLI or server (`uvicorn`, `gunicorn`).

`maintenance-python-eol` follows the same split. It flags a `requires-python` lower bound or a
`.python-version` pin that admits an end-of-life Python (table: endoflife.date). A
`pyproject.toml` without `[project].requires-python` admits every version and is flagged too,
also one with only `[tool.*]` tables or Poetry's unread `[tool.poetry.dependencies].python`.
Fix: a `[project]` table with `name`, `version` (or `dynamic = ["version"]`) and a supported
`requires-python` lower bound; Poetry 2 reads `[project]` (see its migration guide). The workflow is
installed wherever a `pyproject.toml` exists, so after a plugin update a tool-config-only repo
adds that table or removes the workflow. It blocks a PR that touches either file; the weekly
run only reports, as the EOL date passes while the repo stays unchanged. If endoflife.date is
unreachable, the blocking mode fails instead of passing a gate that checked nothing.
