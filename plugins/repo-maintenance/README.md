# repo-maintenance

Maintenance runs for R and Python repos. Each run of `/maintenance-run` executes exactly
one due job from the `MAINTENANCE.md` catalog in the target repo and opens one pull request
on `maintenance/<job>-<YYYY-MM-DD>`, containing a small change, a report, or both.
Report findings that call for a change are filed as one issue each, in the repo the fix
belongs in, so they do not stay buried in the report. Findings left open become re-check
issues.

The plugin never changes the behavior of the repo's own code. It edits only docs, dead
exports, test infrastructure, and the copies it vendored itself (listed in
`maintenance/assets.lock`), keeps every diff under 300 lines, and never commits to the
default branch.

The terms these docs use for the plugin's parts (job, catalog, cooldown, run record,
asset lock, ...) are defined in [`GLOSSARY.md`](../../GLOSSARY.md).

## Quick start

The plugin has three modes, one per skill. All start from the plugin installed as in the
[repository README](../../README.md#quick-start).

### Maintenance runs

Requirements:

- `git`, plus the GitHub MCP tools or `gh` authenticated for the target repo. They open PRs
  and detect open maintenance PRs; `gh` is used through `gh api` (REST), so it also works
  where GitHub's GraphQL endpoint is blocked. A run that cannot list open maintenance PRs
  aborts without a PR.
- R projects: `python3` (3.11+) for the OSV CRAN advisory check; `renv` and `curl` for
  `renv::vulns()` (projects with `renv.lock`); `curl` and CRAN access to install a missing
  muttest 0.3.0 for `mutation-survivors`; optionally `lintr`.
- Python projects: `uv` / `uvx` for `uv audit` (uv 0.11.22+, the first release with SARIF output), `pip-audit` (projects without
  `uv.lock`), `ruff` and `bandit`; `python3` for the `__all__` check of `dead-exports`;
  `uvx` also runs cosmic-ray 8.9.0 for `mutation-survivors`.
- Repos with Bats tests: bash 5+ and `jq` for `mutation-survivors`, plus `curl`, `tar` and
  GitHub access to download bashtion 0.2.0 when it is not on `PATH`.
- Git hooks: `prek` (`uv tool install prek`) for the `prek-hooks` setup script.

A missing tool does not stop a run; it turns the checks that need it into
[blocked checks](#blocked-checks).

In the target repo, start from a clean working tree, then run `/maintenance-run` in Claude
Code. A run started on another branch switches to the default branch and fast-forwards it
first; uncommitted changes or untracked files stop it.

**First run (bootstrap).** If `MAINTENANCE.md` does not exist, the run opens one PR on
`maintenance/init-<YYYY-MM-DD>` and stops. The PR adds the following; the asset list in
`assets/maintenance_assets/asset_list.py` decides which files apply to a repo:

- `MAINTENANCE.md`, the catalog, copied from
  [`assets/MAINTENANCE.template.md`](assets/MAINTENANCE.template.md)
- `scripts/maintenance-scan.sh`, the scanner, with `scripts/maintenance-scan-update-automation.sh`
  and `scripts/maintenance-scan-mutation.sh`, which it sources; for R projects also
  `scripts/maintenance-r-advisories.py` and `scripts/maintenance-new-deps.py`, which it imports,
  and the mutation backend `scripts/maintenance-mutation-r` with its driver `scripts/maintenance-mutation-r.R`
- for Python projects, `scripts/maintenance-mutation-python`, the mutation backend
  the scanner calls (cosmic-ray through `uvx`), with `scripts/maintenance_mutation_suite.py`
  for test process supervision and the copy's git work tree
- the CI gates the repo is missing. Existing gates are left alone and listed in the PR.
  Both the GitHub and the Azure gate (`azure-maintenance-gate.yml`) run
  `scripts/maintenance-instruction-unicode.py`, which the PR adds with them.
  On GitHub that is `maintenance-gate` (plus zizmor for workflow security),
  `maintenance-new-deps` for Python and R projects (with `scripts/maintenance-new-deps.py`),
  `maintenance-python-eol` for Python projects (with `scripts/maintenance-python-eol.py`),
  and, for uv projects, `maintenance-deps-audit`.
- `.github/dependabot.yml` on GitHub, so the SHA-pinned actions stay current: weekly, with a
  7-day cooldown, for the actions and each package ecosystem Dependabot supports in the repo
  (R has none), and for the hook revs in `.pre-commit-config.yaml`. An existing config gets
  only the missing entries; a Renovate repo gets none.
- `maintenance/assets.lock`, one row per copied scanner, helper and gate: path, source,
  plugin commit, and SHA-256 of the copy. For the CI workflows the hash is pin-normalized
  (the ref and `# vX` comment of each `uses:` replaced by a placeholder), because the action
  pins belong to the repo and its Dependabot. The `asset-drift` job compares the copies
  against later plugin versions through it.
- `.pre-commit-config.yaml` from the `prek-hooks` skill (gitleaks, a 5000-token file limit with
  its script `scripts/hooks/check-file-tokens.sh`, plus formatters and linters
  for the detected languages; in shell repos a Bats pre-push hook with the Bats submodules under
  `test/bats/` and a first `test/smoke.bats` when there is none), unless the repo already has a
  hook config.
- commit-SHA pins (`<action>@<SHA> # <tag>`) for the actions of the repo's existing workflows,
  since the gate's zizmor fails tag refs. Its other findings are listed in the PR, not fixed.
- `scripts/maintenance-mutation-bash` for repos with Bats tests, called by `mutation-survivors`.

**Every later run** picks one due job, runs it, and ends with this summary:

```
Job:       <name> (score <x.xx>, cooldown <n>d)
Skipped:   <jobs with an open PR or score < 1>
Result:    <n findings, m of them in the PR, k filed as issues>
PR:        <url or "no PR - report only">
Next job:  <name> (due from <date>)
```

### Ad-hoc jobs

Requirements: `git`, plus the tools the job's scanner needs, as listed under
[Maintenance runs](#maintenance-runs). A missing tool becomes a blocked check here too.

In any repo, bootstrapped or not, run `/ad-hoc-job <job>` in Claude Code, or ask in plain
words ("where does this code swallow errors?"). It runs that one job now, on the checked-out
tree, uncommitted changes included, and answers in the chat. It writes nothing: no branch,
no run record, no report file, no maintenance PR, and the job's cooldown is unchanged, so
the rotation still runs it on schedule. It needs no clean tree and never switches branch.
`--diff <base>` limits the job to what `<base>...HEAD` brings, to review a PR.

The job runs in the read-only `job-runner` agent, which declares no
editing tool and uses the session's model. It reads the job's entry in
`skills/maintenance-run/references/jobs.md`, the same entry a run reads, and runs the
plugin's own scanner, never a copy vendored into the repo. Change jobs (`doc-drift`,
`dead-exports`, `test-flakiness`) return their change as a proposed diff. Issues are filed
only on request, by `maintenance-run` step 6; a blocked scan files none. `asset-drift` needs
a bootstrapped repo, because it compares against the asset lock. The jobs and their modes are in
[`skills/ad-hoc-job/SKILL.md`](skills/ad-hoc-job/SKILL.md).

### Git hooks only

Requirements: `git`, and `prek` (`uv tool install prek`). R repos also need `Rscript` for the
`lintr` hook. Shell repos need network access, because the setup clones the Bats submodules.

In the target repo, run `/prek-hooks` in Claude Code. It detects Python, R and shell, writes
`.pre-commit-config.yaml` from the plugin's pinned fragments (gitleaks and a 5000-token file
limit in every repo), and installs the hooks. It stops if the repo already has a hook
config.

Then commit the config, and format the whole repo once, in a commit of its own:

```bash
prek run --all-files
```

The skill walks through that commit, lint findings, and a CI formatter the hooks would
fight: [`skills/prek-hooks/SKILL.md`](skills/prek-hooks/SKILL.md). A later `/maintenance-run`
bootstrap keeps an existing hook config.

## The dividing line: CI gate, scanner, or agent

A linter answers on every pull request, in seconds; an agent run answers once per cooldown and
takes a whole run. A check given to the agent that a tool settles burns run slots, and a
question of judgment given to a tool can only pass or fail. So each check sits in one of four
layers, and a job belongs in the catalog only if a question is still open after the tools
have run.

| Layer | Decides | Examples |
|---|---|---|
| CI gate (blocks) | The tool | gitleaks, ruff default rules, bandit, lintr (via the repo's `.lintr`), zizmor, invisible characters in instruction files, `uv audit` on lockfile PRs, Python EOL on `pyproject.toml` / `.python-version` PRs |
| CI report (flags) | The tool | `maintenance-new-deps`: new dependencies missing from, or brand-new on, PyPI/CRAN |
| Scanner (finds) | `maintenance-scan.sh`, `maintenance-assets.py check` | `renv::vulns`, OSV CRAN advisories vs. `DESCRIPTION`, pip-audit (no `uv.lock`), `__all__` and grep candidates, copies that drifted from the installed plugin |
| Catalog (judges) | `maintenance-run` | Breaking-change risk, is this export really dead, doc drift, error edges |

`security-footguns` moved entirely into the CI gate. `dead-code` was narrowed to
`dead-exports`, the part no linter can judge across the package boundary.

The `instruction-unicode` job reads every tracked instruction file (`AGENTS.md`, `CLAUDE.md`,
`SKILL.md`, `.claude/`, ...) and fails on invisible characters: zero-width, bidirectional and tag
characters that can carry text a reviewer does not see in a diff. Emoji joiners and variation
selectors pass only inside an emoji. Both gates call `assets/maintenance-instruction-unicode.py`,
so which files and characters count is decided there alone; its `--help` lists them. Readable
but malicious text still needs review. A repo whose agents load an instruction file outside
those paths, such as a routine prompt under `docs/`, adds it to its own gate's call with
`--include FILE`; an included file that is not tracked fails the job, so moving it needs the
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

`maintenance-python-eol` follows the same split. It flags a `requires-python` lower bound or a
`.python-version` pin that still admits an end-of-life Python (table: endoflife.date). It blocks
a PR that touches either file; the weekly scheduled run only reports, because the EOL date
passes while the repo stays unchanged. If endoflife.date is unreachable, the blocking mode
fails instead of passing a gate that checked nothing.

## How a job is chosen

Every run executes one job, but the catalog holds several, with cooldowns from 7 to 30 days.
The run needs a rule that picks the most overdue one and lets no short-cooldown job starve the
others:

```
score = (today - last_run) / cooldown_days
```

`last_run` is the date of the job's newest run record. Every run writes one,
`maintenance/runs/<YYYY-MM-DD>-<job>.md`, and edits nothing else that runs share except
*Backlog* (see *Runs* in MAINTENANCE.md); `assets/maintenance-runs.py due` computes the
scores (format and migration: `skills/maintenance-run/references/run-records.md`).

The highest score wins. A job that has never run scores infinity. Ties go to catalog
order, and a score below 1 means not due. A job with an open `maintenance/` PR is skipped
as in progress. When nothing is due, the run reports that and ends. That counts as a
successful run.

Scoring is relative on purpose. If jobs were picked by absolute date, the 7-day job would
take every slot.

The cooldown starts when the PR is merged: the run record reaches the default branch with
it. Until then, the skip rule keeps an unmerged PR from being duplicated, and a PR closed
unmerged leaves its job due.

## Job catalog

| Job | Open question the run answers |
|---|---|
| `deps-audit` | Will these updates break me? Does this advisory hit code we call? |
| `doc-drift` | Do the docs still describe what the code does? |
| `dead-exports` | Is this export really dead outside the package? |
| `error-edges` | Where does the code swallow an error silently? |
| `test-flakiness` | Is the time, randomness, or network dependency intentional? |
| `perf-quickwins` | Measurably slow, or just ugly? |
| `semantic-duplication` | Does this logic already exist elsewhere in a different shape? |
| `asset-drift` | Is the adapted copy a change to keep, or drift to resolve? |
| `mutation-survivors` | Is this survivor a real test gap or an equivalent mutant? |

The template is the source of truth for cooldowns and output type (PR or report), except
that a repo can retire a job by setting its cooldown to `off`: never due, and not proposed
again by `asset-drift`. Template:
[`assets/MAINTENANCE.template.md`](assets/MAINTENANCE.template.md). Evidence rules and abort
criteria per job are in
[`skills/maintenance-run/references/jobs.md`](skills/maintenance-run/references/jobs.md).
Once bootstrapped, each target repo's own `MAINTENANCE.md` is what the skill reads.

## Plugin layout

```
plugins/repo-maintenance/
  skills/maintenance-run/SKILL.md            run procedure: job choice, diff budget, PR, status
  skills/maintenance-run/references/         jobs.md (per-job details, evidence rules), deps-audit.md (deps-audit scan sources and abort criteria), run-records.md (run record format, migration), sync-default-branch.sh (precondition 1), setup-dependabot.sh, fix-artipacked.sh, bootstrap.md (first-run procedure), bootstrap-r.md (R packages in the bootstrap)
  skills/ad-hoc-job/SKILL.md                 ad-hoc job: one catalog job on request, read-only, answered in the chat; mode table per job
  skills/prek-hooks/SKILL.md                 git hook setup with prek, standalone or from the bootstrap
  skills/prek-hooks/references/              setup-hooks.sh, the hook fragments it assembles, check-file-tokens.sh, decisions.md (why each tool and pin, maintainer-only known issues)
  agents/job-runner.md                       read-only agent that runs one job for ad-hoc-job (Read, Grep, Glob, Bash)
  assets/MAINTENANCE.template.md             catalog, copied into the repo on the first run
  assets/maintenance-assets.py               asset list, bootstrap copy, lock, asset-drift scanner; runs from the plugin, never copied
  assets/maintenance-runs.py                 run records: next due job, check report references, record a run, migrate old catalogs; runs from the plugin, never copied
  assets/maintenance_assets/                 the modules of both scripts, one per topic (asset list, lock, pins, catalog, runs); never copied
  assets/maintenance-scan.sh                 deterministic scanner (deps-audit, dead-exports, test-flakiness, mutation-survivors)
  assets/maintenance-scan-update-automation.sh  Renovate/Dependabot config detection of deps-audit, sourced by the scanner
  assets/maintenance-scan-mutation.sh        mutation-survivors job: scope, cap, dispatch to the language backends, sourced by the scanner
  assets/maintenance-mutation-bash           Bash backend of mutation-survivors: bashtion at a pinned version and SHA-256, run against the Bats tests of each source
  assets/maintenance-mutation-r              R backend of mutation-survivors: muttest 0.3.0, else the CRAN tarball at a pinned SHA-256 in a temporary library; runs the driver (R projects)
  assets/maintenance-mutation-r.R            its driver: plan, narrowed run, full-suite confirmation, records
  assets/maintenance-mutation-python         Python backend of mutation-survivors: cosmic-ray 8.9.0 via uvx, annotation filter, crash/assertion kill split, full-suite recheck
  assets/maintenance_mutation_suite.py       Process-group supervision and the git work tree for the Python mutation backend
  assets/maintenance-new-deps.py             new-dependency check (PyPI/CRAN), run by maintenance-new-deps
  assets/maintenance-python-eol.py           Python end-of-life check, run by maintenance-python-eol
  assets/maintenance-instruction-unicode.py  invisible characters in instruction files, run by both maintenance gates
  assets/maintenance-r-advisories.py         R advisory check (OSV CRAN vs. DESCRIPTION), run by the scanner
  assets/ci/                                 CI: GitHub Actions (gate, deps audit, new deps, Python EOL), Azure Pipelines
```

The Python backend runs the suite in parallel copies containing tracked and non-ignored
untracked files. It uses the same interpreter as the backend, confirms narrow-suite
survivors against the full suite, and chains any existing `sitecustomize` hook. Uncaught
exceptions other than `AssertionError` are recorded as crash kills. The per-mutant timeout
is 10 times the serial baseline, so a busy host or a short baseline can turn a slow test
into a timeout kill.

## Blocked checks

The scanner reports missing tools and unreachable sources (HTTP 403/5xx, DNS, proxy) as
blocked checks with exit 6 ([Exit codes](#exit-codes)) instead of silently skipping them; the
run then delivers a report PR and files one issue per blocked source. A check that fails
with an error of its own prints `[not checked]` and does not change the exit code; the run
reports it as not covered and files the error as a finding.

## Exit codes

The plugin's scripts share one table, so a code means the same from every script: 4 is a
refused write, never a blocked check. Each script lists the codes it uses and what they cover
there, in its `--help` or its docstring.

| Code | Meaning |
|---|---|
| 0 | ok |
| 2 | usage |
| 3 | environment |
| 4 | refused, nothing written |
| 5 | nothing to work on |
| 6 | blocked: a tool is missing or a source is unreachable |

Exit 1 is not in the table. A script that uses it says what it means there, for example a
finding in a blocking gate.

## Sunset condition

Review date: 2026-12-01. The condition measures yield, not usage: a merged report PR only
starts its job's cooldown. A job's yield is counted per run, as issues filed from its report
that a merged PR closed plus its merged change PRs. A job whose last three runs (all its
runs, if it has fewer) yielded nothing is retired with the cooldown `off`; once every job is
retired, the plugin is not earning its keep, so replace it with a manual checklist and
uninstall it. The wording is the same in `assets/MAINTENANCE.template.md` and in every catalog.

The Python EOL gate has its own review date: 2027-06-28. If it has not flagged or blocked a
single `requires-python` / `.python-version` bump in any target repo by then, demote it to a
line in the `deps-audit` catalog job or remove it.

The zizmor job has its own review date: 2027-03-01. If it has not produced a single finding
in any target repo by then, raise it to `persona: pedantic` or remove it.

Origin: prompt idea by Fabian Distler, 2026-09-01, developed with the `idee-zu-artefakt` skill.
