# Dependency audit

**Where the scan runs:**

- uv projects (`uv.lock`) with GitHub Actions: in CI, workflow `maintenance-deps-audit`
  (`uv audit`). It blocks PRs that touch `uv.lock` / `pyproject.toml` and uploads a weekly
  SARIF report (artifact `uv-audit`). This job triages the latest weekly report. Findings
  keep that scheduled run green. A **failed** scheduled run means the audit did not run (a
  stale `uv.lock`, or OSV or the index unreachable; the uv error is in the run log): report
  deps-audit as blocked, not as "no findings", and do not triage its artifact.
  `scripts/maintenance-scan.sh deps-audit` prints that run's ID, date and conclusion
  (`Latest scheduled run:`), read through the GitHub REST API. It prints `[blocked] uv audit
  in CI` when gh is missing or the query fails, `[not checked]` when no completed scheduled
  run exists, and `[skipped]` without a github.com origin: then no weekly report shows the
  scan ran, so report the Python vulnerability scan as not covered.
- Everything else: `scripts/maintenance-scan.sh deps-audit` - `renv::vulns()` against the
  Posit PM API (needs `renv.lock`), the DESCRIPTION constraints against the OSV CRAN advisories
  (`maintenance-r-advisories.py`, needs only python3), `old.packages()`, the outdated Python
  packages (`uv tree --outdated` from `uv.lock`, else `uv pip list --outdated` in the project
  environment), and `uv audit` locally (uv projects without the workflow) or
  `pip-audit -r <file>` for each `requirements*.txt` / `*.requirements.txt` at any depth
  (not in `vendor/`, `third_party/`, `node_modules/`, virtualenv or `fixtures/`/`testdata/`
  directories), each its own check. An OSV CRAN `FLAG` says the DESCRIPTION constraint admits
  an affected version, not that one is installed; the fix it names (raise the lower bound)
  goes into the report. Without `DESCRIPTION`, `pyproject.toml` or such a requirement file it
  prints `[skipped]` for the package audit and only checks Renovate and Dependabot (below).
  `[skipped]` means no tooling coverage, not "nothing found", so the run reports deps-audit
  as not covered rather than clean. `[not checked]` means a check failed with an error of
  its own (the traceback is above the line): report that check as not covered and the error
  as a finding, which step 6 files as an issue.

What a tool decides conclusively (is package X in version Y affected) does not belong in this
job. Add per finding:

- Reachability - does the advisory hit a code path we actually call? `uv audit` and
  `pip-audit` know only package + version, not usage. Check with `git grep` against the
  affected API named in the advisory.
- Breaking-change risk of the fix version - NEWS.md or changelog **read**, not guessed.
  Cite the source.
- Affected call sites in the repo (`git grep`) and rough migration effort.
- Decision: `upgrade now` / `pin` / `--ignore-until-fixed <ID>` with a review date /
  `leave open` with a reason, the condition that would change it, and a re-check date.
  SKILL.md step 6 files a `leave open` finding as a re-check issue.
  An ordinary newer release (no advisory against the version in use) that is still inside
  the repo's dependency wait (Dependabot `cooldown`, uv `exclude-newer`) is no finding, so
  not `leave open` either: the report lists it with the date it becomes eligible, and the
  run files no issue for it. After the wait the updater, or the next run of this job,
  proposes it again; an issue filed now could not be worked on before that date and would
  only wait in the maintainer's list (fabiandistler/agents#1574). An advisory against the
  version in use stays a finding, even while its fix version is inside the wait.

If neither Renovate nor Dependabot is configured, add that as a separate recommendation:
the plain update work belongs there, not in an agent run.

A Dependabot config alone does not prove that Dependabot runs: its update jobs can wait for a
runner label nothing serves and end `cancelled`, which notifies nobody (#146). With a
Dependabot config and a `github.com` `origin`, the scanner paginates dynamic workflow runs
with `gh api` and checks up to the 3 newest completed Dependabot update runs.
An unsupported origin is `[skipped]`. If no completed Dependabot run is found, the result is
`[not checked]`. A `[finding] Dependabot:` line names the run IDs when every checked run
ended `cancelled`, or the runner label the newest run's job requested when that label is
not GitHub-hosted and no runner took the job (`runner_id` 0). Report Dependabot as configured
but not working, with those IDs and the label, and report the update work it should do (the
action pins, the version bumps) as not covered, not as "belongs to Dependabot". `gh` missing or
the API unreachable is `[blocked]` (exit 6). Listing the runners needs admin rights, and the
Claude Code session proxy denies that path (HTTP 403); when it is unreadable, that detail is
`[not checked]` and the label finding stands without it.

Known gaps of the tools - the reason this job exists at all:

- `uv audit` and `pip-audit` both query OSV. Switching brings speed, native SARIF and
  lockfile integration, not more coverage.
- `uv audit` needs `uv.lock`; it does not read `requirements.txt` (as of uv 0.12).
- The malware check (`UV_MALWARE_CHECK=1`) acts on `uv sync` / `uv add`, not on `uv audit`,
  and skips Git dependencies, direct URLs, local paths and private mirrors.
- File-level PyPI yanks are not reported.
- Neither check looks into package contents; both rely on names and versions already
  registered in OSV.
- The OSV CRAN check compares DESCRIPTION constraints, not installed or locked versions, and
  skips transitive dependencies; `renv::vulns()` covers those where a `renv.lock` exists.
- `old.packages()` needs R and access to a CRAN mirror; without either the scanner reports
  the check as `[blocked]` (exit 6), not as "no outdated R packages".
- `uv audit` exits 1 on findings and 2 on any error, which the scanner reports as
  `[blocked]`; that includes a stale `uv.lock` under `--locked`, so read the uv error above
  the line. `pip-audit` exits 1 on findings and on any error alike, so the scanner judges
  its JSON report instead (#318): a report ends in a `pip-audit:` line with the count of
  known vulnerabilities, or "no known vulnerabilities". No report after a network error is
  `[blocked]` (exit 6); any other failure, such as a requirement no index has, is
  `[not checked]`. Read the pip-audit error above the line.
- Outdated Python packages: with `uv.lock` the scanner runs `uv tree --outdated --depth 1
  --frozen`, which reads the lock and needs no environment. Without index access it still
  exits 0 and prints the tree without `(latest: ...)` marks (checked with `--offline`, uv
  0.11.32), so a tree without marks after a network error is not "nothing outdated". Without
  `uv.lock`, `uv pip list --outdated` does not fail outside a virtual environment: it falls
  back to the system interpreter and lists the machine's packages, not the project's. The
  scanner runs it only when `.venv` or `$VIRTUAL_ENV` exists and otherwise reports it as
  `[blocked]` (no project environment). Either command failing prints `[skipped]`.

Newly added dependencies are checked per PR, not here: the workflow `maintenance-new-deps`
flags direct dependencies that are not in PyPI/CRAN or are brand-new there (slopsquatting on
hallucinated package names). If a flagged package was merged anyway, re-check it in this job.

**Do not:** bump versions. This job delivers only the report.

**One-off check, not a job:** an `issue_comment` trigger that acts on any commenter (the npm
"comment `publish`" pattern) has no zizmor rule - `dangerous-triggers` covers only
`pull_request_target` and `workflow_run`. If a repo has such workflows, list them in the
report:

```bash
grep -rl 'issue_comment' .github/workflows/ 2>/dev/null | xargs -r grep -L 'author_association'
```
