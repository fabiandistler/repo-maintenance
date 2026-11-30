# Job details

Eight jobs. Each has an open question that no tool answers - otherwise it would be a CI gate.
For every job: a finding without evidence is not reported.

---

## 1 - deps-audit  (scanner: yes, output: report, cooldown 7d)

**Open question:** Will these updates break me, and does this advisory hit code we call?

**Where the scan runs:**

- uv projects (`uv.lock`) with GitHub Actions: in CI, workflow `maintenance-deps-audit`
  (`uv audit`). It blocks PRs that touch `uv.lock` / `pyproject.toml` and uploads a weekly
  SARIF report (artifact `uv-audit`). This job triages the latest weekly report. Findings
  keep that scheduled run green. A **failed** scheduled run means the audit did not run (a
  stale `uv.lock`, or OSV or the index unreachable; the uv error is in the run log): report
  deps-audit as blocked, not as "no findings", and do not triage its artifact.
- Everything else: `scripts/maintenance-scan.sh deps-audit` - `renv::vulns()` against the
  Posit PM API (needs `renv.lock`), the DESCRIPTION constraints against the OSV CRAN advisories
  (`maintenance-r-advisories.py`, needs only python3), `old.packages()`, the outdated Python
  packages (`uv tree --outdated` from `uv.lock`, else `uv pip list --outdated` in the project
  environment), and `uv audit` locally (uv projects without the workflow) or
  `pip-audit -r requirements.txt`. An OSV CRAN `FLAG` says the DESCRIPTION constraint admits
  an affected version, not that one is installed; the fix it names (raise the lower bound)
  goes into the report. Without `DESCRIPTION`, `pyproject.toml` or `requirements.txt` it
  prints `[skipped]` for the package audit and only checks Renovate and Dependabot (below).
  `[skipped]` means no tooling coverage, not "nothing found", so the run reports deps-audit
  as not covered rather than clean. `[not checked]` means a check failed with an error of
  its own (the traceback is above the line): report that check as not covered and the error
  as a finding, which step 5b files as an issue.

What a tool decides conclusively (is package X in version Y affected) does not belong in this
job. Add per finding:

- Reachability - does the advisory hit a code path we actually call? `uv audit` and
  `pip-audit` know only package + version, not usage. Check with `git grep` against the
  affected API named in the advisory.
- Breaking-change risk of the fix version - NEWS.md or changelog **read**, not guessed.
  Cite the source.
- Affected call sites in the repo (`git grep`) and rough migration effort.
- Decision: `upgrade now` / `pin` / `--ignore-until-fixed <ID>` with a review date /
  `leave open` with a reason.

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
  the line. `pip-audit` exits 1 on findings and on a failed OSV query alike: the scanner
  marks it blocked only when the tool is missing, so read its output for a network error.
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

---

## 2 - doc-drift  (scanner: no, output: PR, cooldown 14d)

**Open question:** Do the docs still describe what the code does?

**Baseline:** green, as required by precondition 2. Red or missing -> report the drift
instead of correcting the documentation.

README, vignettes, roxygen2 blocks, docstrings against actual behavior:
argument names, defaults, return types, examples that no longer run.

Prove it by **running** the examples, not by reading them. In R:
`devtools::run_examples()`, build the vignettes. In Python: doctest or run the code blocks.

**Only docs are touched, never code.** A code fix to rescue the docs is a behavior change -
the finding then goes into `maintenance/reports/<YYYY-MM-DD>-doc-drift.md` in the same PR,
not into the diff, and SKILL.md step 5b files it as an issue.

---

## 3 - dead-exports  (scanner: yes, output: PR, cooldown 14d)

**Open question:** Is this export really dead across the package boundary?

Unused local variables and imports are the CI gate's job (`ruff F401/F841`,
`lintr::object_usage_linter`). This job handles only the rest: exported functions that no
linter can judge, because their use lies outside the file.

`scripts/maintenance-scan.sh dead-exports` lists candidates: NAMESPACE exports with no
reference in tests/, vignettes/, inst/, demo/, and each `__all__` name in a tracked `*.py`
file with no `git grep -w` hit outside its top-level package (a use by a sibling module of the
same package does not count; untracked files such as `.venv` are not read). Without
`DESCRIPTION`, `pyproject.toml` or `requirements.txt` it exits 3: no tooling coverage, not
"nothing found". Without Rscript or python3 it reports that check as `[blocked]` and exits 6,
so a scan that never ran does not read as "no candidates". A tracked `*.py` file Python
cannot parse is listed above a `[not checked]` line: its `__all__` was not read. So is an
`__all__` that is not a list or tuple of string literals (`["a"] + ["b"]`, a call, a name),
as `cannot read __all__ (not a literal): <file>:<line>`; its string items are still checked.

Prove each candidate individually before removing it:

- `git grep -n <name>` across the whole repo
- NAMESPACE / `__all__` / re-exports
- vignettes, tests, `inst/`, examples
- reverse dependencies (`tools::dependsOnPkgs`; for internal packages: consumer repos)
- `git log -S<name>` - recently added probably means intentional, do not remove
- dynamic calls: `do.call`, `getExportedValue`, `match.fun`, `getattr`, registry patterns

No evidence, no removal. Put the evidence for each removal in the PR description. A finding
this PR may not fix because the fix would change behavior goes into
`maintenance/reports/<YYYY-MM-DD>-dead-exports.md` in the same PR; SKILL.md step 5b files it.

**Abort:** no test suite or red baseline -> no removal. The candidates and their evidence go
into `maintenance/reports/<YYYY-MM-DD>-dead-exports.md` as a report PR, and step 5b files an
issue for each removal the evidence supports.

---

## 4 - error-edges  (scanner: no, output: report, cooldown 14d)

**Open question:** Where does the code swallow an error someone should see?

API and IO edges without error handling, or that swallow errors silently:

- `try(..., silent = TRUE)` without checking the result
- `except Exception` that swallows the error in a way ruff's `BLE001` (CI gate) does not
  see: a narrow `except` that still hides the failure, or a `# noqa: BLE001` whose reason no
  longer holds
- unhandled HTTP status codes, missing `stop_for_status()`
- file access without an existence or permission check
- `warning()` instead of `stop()` where computation continues

Report with file/line, impact when it fails, proposal.

**No PR** - every fix changes behavior.

---

## 5 - test-flakiness  (scanner: yes, output: PR, cooldown 30d)

**Open question:** Is this time, randomness, or network dependency in the test intentional?

`scripts/maintenance-scan.sh test-flakiness` lists candidates via grep (Sys.time, sample
without set.seed, sleep, real HTTP calls) plus a cross-check for seeds that are set. It needs
no `DESCRIPTION` or `pyproject.toml`, so it also covers shell-only repos.

Replace only the source of nondeterminism:

- randomness -> `withr::local_seed()`, `set.seed()` in the test, fixed seed in a pytest fixture
- time -> frozen time, injected clock, fixture date
- network -> `httptest2`/`vcr`, `responses`/`respx`, local fixture

**Assertions stay unchanged.** A test that checks something different afterwards is not a fix
but a new test - and does not belong in this PR. A flaky test that needs such a change goes
into `maintenance/reports/<YYYY-MM-DD>-test-flakiness.md` in the same PR; SKILL.md step 5b
files it.

---

## 6 - perf-quickwins  (scanner: no, output: report, cooldown 30d)

**Open question:** Is this measurably slow, or does it just look ugly?

N+1 patterns and excessive copying. In R especially:

- `rbind`/`cbind` in loops instead of `rbindlist` / preallocation
- `data.frame` copies instead of `data.table` reference semantics (`:=`, `set()`)
- `for` over rows instead of a vectorized operation or `by` grouping
- repeated `merge`/`join` in loops instead of one keyed join

In Python: query in a loop, `pd.concat` in a loop, `.apply` where vectorization works.

Every claim needs a **measurement** (`bench::mark`, `system.time`, `timeit`) or at least a
complexity argument with an order of magnitude. "Seems slow" is not a finding and does not
go into the report.

**No PR** - performance changes are behavior changes until they are measured.

---

## 7 - semantic-duplication  (scanner: no, output: report, cooldown 30d)

**Open question:** Does this logic already exist elsewhere in a different shape?

Agent-written code accumulates the same logic written differently in several places.
Token-based duplicate detectors do not see it, and a diff review only sees one side of it.

Scope: functions added or changed since the job's last run (its `last` date in the
`maintenance-runs.py due` output), compared against the rest of the package.

```bash
git log --since=<last_run> --name-only --pretty=format: -- '*.R' '*.py' | sort -u
```

Report two kinds of findings:

- **Semantic duplicates** - two functions that compute the same result for the same input,
  even with different names, structure, or libraries.
- **Speculative abstraction** - parameters no caller passes (other than the default),
  abstractions with exactly one implementation, wrappers that only forward to one call.
  Check every caller with `git grep -n <name>`, including tests and vignettes.

Evidence per finding:

- both locations (file:line), or for speculative abstraction every call site
- why the behavior is equivalent: a shared test case, or the same input run through both
  and producing the same output. "Looks similar" is not evidence.

**No evidence, no finding.** Similar code that handles a different edge case is not a
duplicate - name the difference in the report instead.

**No PR** - merging duplicates changes call sites.

---

## 8 - asset-drift  (scanner: yes, output: PR or report, cooldown 30d)

**Open question:** Is the adapted copy a change to keep, or drift to resolve?

The bootstrap copies plugin assets into the repo (scanner, helpers, CI gates) and records
each copy in `maintenance/assets.lock`: path, source, plugin commit, SHA-256 of the copy as
written. A plugin update changes none of these copies. Where `.pre-commit-config.yaml` runs the
token hook, `scripts/hooks/check-file-tokens.sh` is an asset too; setup-hooks.sh writes it,
so `update` gives it its first row. Not a CI gate: the reference is the
installed plugin, which CI does not have.

**Action pins belong to the repo.** For the workflows from `assets/ci/` the hash is
pin-normalized: the ref and trailing `# vX` comment of every `uses: <action>@<ref>` are
replaced by a placeholder first (local `./` and `docker://` uses stay as they are; scripts
are hashed raw). A copy that differs only in pins - a Dependabot bump - counts as unchanged.

**Scanner:** it runs from the plugin, not from `scripts/`, and is read-only:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" check --ci <github|azure|none>
```

One line per asset, by state:

- `outdated` - the copy still matches its lock row, the plugin changed. Replacing it loses
  nothing: `update` it.
- `unlocked` - the copy matches the plugin but has no current lock row (a repo bootstrapped
  before the lock existed). `update` writes the row.
- `adapted` - changed here since the copy, and the plugin differs. Report.
- `pinned-twice` - would be `outdated`, but the workflow pins one action to two refs, so
  which pin to keep cannot be decided. Report.
- `unknown` - differs from the plugin and has no lock row. Report: an older plugin version
  and a local edit look the same.
- `absent` - an asset that applies was never copied, e.g. a script an updated gate now
  calls. `update` refuses it; `copy --ci <github|azure|none>` copies and locks it as the
  bootstrap does and keeps every existing file. Check its `--dry-run` first: it also
  restores `deleted` files, so with a `deleted` line report instead.
- `deleted`, `retired` - a locked file is gone, a lock row names an asset the plugin no
  longer ships. Report.
- `current` and `symlink` need nothing.

Then the hook config against each prek-hooks fragment it runs a hook of (same `repo:`):
`missing-hook` (a fragment hook the config lacks) and `changed-hook` (a stanza differing in
a key other than `rev:`; line-based, so reformatting counts).

Then the catalog against the template: `missing-job` (a template job this `MAINTENANCE.md`
lacks), `changed-job` (scanner, output or cooldown differ) and `changed-question`. A job the
repo retired (cooldown `off`) is none of these: its row stays, so it is not missing, and its
differences from the template are on purpose.

**PR** when there is something to apply, on the normal 300-line budget:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" update <path>...
python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" append-jobs
```

`update` takes only `outdated` and `unlocked` paths and refuses the whole call otherwise.
Like `copy`, it finds the plugin's commit for the lock itself; where it cannot (a synced
plugin has no `.git`), it exits 2 and says how to pass `--plugin-sha`.
For a workflow it takes the content from the plugin and the pins from the repo: every action
the repo already pins keeps the repo's ref and comment, an action new to the repo gets the
plugin's pin. An update never downgrades a pin, and the repo's Dependabot keeps owning them.
`append-jobs` appends each missing job's row (renumbered; `-` in a `Last run` column that a
catalog not yet migrated to run records still has) and its open question; existing rows and
local edits stay byte-identical. List the
re-added jobs in the PR. Updates that do not fit the budget go under *Backlog*.

**Report** everything else in `maintenance/reports/<date>-asset-drift.md`: per `adapted` or
`unknown` copy the `diff -u` of the copy against `${CLAUDE_PLUGIN_ROOT}/<source>`, and a
recommendation - keep the adaptation (then say what the plugin should learn from it), or
take the plugin's version by hand in a normal PR. `missing-hook`, `changed-hook`,
`changed-job` and `changed-question` are reported the same way; the local catalog wins until someone decides otherwise.

**Gate-weakening hunks.** In an `adapted` or `unknown` copy of a workflow from `assets/ci/`,
read every hunk for a change that stops a blocking step from failing the job, or stops the
gate from running on pull requests:

- a dropped job or blocking step, or one given `if: false` (or any `if:` under which it no
  longer runs on pull requests) - unless it checks a language the repo does not have, such
  as `r-lint` dropped from a Python-only repo
- a dropped `pull_request` trigger (GitHub) or `pr:` trigger (Azure)
- `continue-on-error: true` (GitHub) or `continueOnError: true` (Azure) on a job or a
  blocking step
- `|| true`, `|| :`, `|| exit 0` or a similar fallback on a blocking step
- a changed blocking flag or exit code: `--mode block` turned into `--mode report`,
  `quit(status = 1)` into `quit(status = 0)`, an `--exit-zero`, a dropped `--strict`,
  `exit 1` into `exit 0`
- a dropped `set -e` in an Azure `script` step

The report lists these hunks under their own heading per copy, apart from the rest of the
diff, and recommends taking the plugin's version for each of them, whatever it recommends
for the rest: keeping an R job dropped from a Python-only repo is an adaptation, keeping
an `|| true` on a remaining blocking step is not. A step the plugin marks `(report)` never
blocks there and is no gate to weaken. The output stays the report: this job never
overwrites the copy, not even for these hunks.

**Do not:** overwrite an `adapted` or `unknown` copy, edit the lock by hand, or edit
`.pre-commit-config.yaml` or `test/bats/`; of the prek-hooks files, `update` takes only
`scripts/hooks/check-file-tokens.sh`.

**Known limit (v1):** the lock knows only the hash of the copy it wrote, not the plugin's
history. A copy from before the lock therefore reads as `unknown` unless it equals the
current plugin (pins aside), and ends in the report, never in an overwrite.
