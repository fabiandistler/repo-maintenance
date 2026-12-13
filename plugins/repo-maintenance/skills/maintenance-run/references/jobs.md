# Job details

Ten jobs. Each has an open question that no tool answers - otherwise it would be a CI gate.
A job's row and its open question live in one place: the numbered list under `## Jobs` in
the catalog template, `${CLAUDE_PLUGIN_ROOT}/assets/MAINTENANCE.template.md` (in a
bootstrapped repo, the copy in its `MAINTENANCE.md`). This file holds each job's evidence
rules and abort criteria. For every job: a finding without evidence is not reported.

---

## deps-audit

Read [Dependency audit](deps-audit.md) for the scan sources, evidence requirements, and abort criteria.

---

## doc-drift

**Baseline:** green, as required by precondition 3. Red or missing -> report the drift
instead of correcting the documentation.

README, vignettes, roxygen2 blocks, docstrings against actual behavior:
argument names, defaults, return types, examples that no longer run.

Prove it by **running** the examples, not by reading them. In R:
`devtools::run_examples()`, build the vignettes. In Python: doctest or run the code blocks.

**Only docs are touched, never code.** A code fix to rescue the docs is a behavior change -
the finding then goes into `maintenance/reports/<YYYY-MM-DD>-doc-drift.md` in the same PR,
not into the diff, and SKILL.md step 6 files it as an issue.

---

## dead-exports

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
`maintenance/reports/<YYYY-MM-DD>-dead-exports.md` in the same PR; SKILL.md step 6 files it.

**Abort:** no test suite or red baseline -> no removal. The candidates and their evidence go
into `maintenance/reports/<YYYY-MM-DD>-dead-exports.md` as a report PR, and step 6 files an
issue for each removal the evidence supports.

---

## error-edges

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

## test-flakiness

`scripts/maintenance-scan.sh test-flakiness` lists candidates via grep (Sys.time, sample
without set.seed, sleep, real HTTP calls) plus a cross-check for seeds that are set. It needs
no `DESCRIPTION` or `pyproject.toml`, so it also covers shell-only repos.

Replace only the source of nondeterminism:

- randomness -> `withr::local_seed()`, `set.seed()` in the test, fixed seed in a pytest fixture
- time -> frozen time, injected clock, fixture date
- network -> `httptest2`/`vcr`, `responses`/`respx`, local fixture

**Assertions stay unchanged.** A test that checks something different afterwards is not a fix
but a new test - and does not belong in this PR. A flaky test that needs such a change goes
into `maintenance/reports/<YYYY-MM-DD>-test-flakiness.md` in the same PR; SKILL.md step 6
files it.

---

## perf-quickwins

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

## semantic-duplication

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

## asset-drift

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

The mutation scanner `scripts/maintenance-scan-mutation.sh` and its backends
`scripts/maintenance-mutation-<lang>` are one contract (mutation-survivors): `update` a backend only
together with the scanner, or when the scanner already matches the plugin. While the scanner
is `adapted` or `unknown`, report the backends with it instead. `scripts/maintenance-mutation-python`
imports `scripts/maintenance_mutation_suite.py` and `scripts/maintenance_mutation_hook.py` from
its own directory: update or re-copy the three together.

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

---

## mutation-survivors

A survivor is a mutant the full test suite does not detect. It shows a test gap, a behavior
no test pins, unless it is an equivalent mutant, which no test could tell from the original.
A mutation score cannot tell the two apart, so this is a job and not a gate.

`scripts/maintenance-scan.sh mutation-survivors` takes no flags. Its scope, in this order:
the `- mutation-survivors: <path>` bullets under *Backlog*, the R, Python and Bash sources
changed since the job's newest run record (30 days on the first run; most commits first),
and the sources of changed tests. A test maps to each source whose file stem is a prefix of
the test's stem without `test_` or `test-`; a test with none prints `[mutation] not mapped`.
One backend per language, `scripts/maintenance-mutation-<lang>`, checks the unmutated suite,
mutates temporary copies within its share of 300 mutants and prints a count line. A
language's share is what is left of the 300 divided by the languages still to run, in the
order of each language's first file, so the first cannot take the whole cap; what one does
not plan goes to the languages after it. Only
survivors of the full suite become `[finding]` lines, with the change and, where the tool
gives one, a reproduction.

- `[finding]` - judge each: test gap or equivalent mutant. List the equivalent mutants in
  the report with the reason. Group the test gaps by test theme, one finding per theme;
  SKILL.md step 6 files each. The run writes no tests.
- `[skipped]`, `[blocked]` or `[not checked]` for a language - no coverage, not zero
  survivors.
- `[not checked] r: run budget exhausted: a mutant timed out, ...` - the R backend treats a
  timeout as a failed run: muttest's timeout is one budget for the whole call, so after one
  mutant times out no kill count is trusted. R always reports `count timeout 0`; the Python
  and Bash backends count each timed-out mutant and keep the rest of the run.
- `[blocked] <lang>: tool missing - maintenance-mutation-<lang> next to the scanner` - the
  bootstrap copies a backend only with its marker (Bash: Bats tests; R: `DESCRIPTION`;
  Python: `pyproject.toml` or `requirements.txt`). Without it, this is no coverage by
  design: report it, file no issue for it. With it, `asset-drift` lists the backend as
  `absent`.
- `[mutation] deferred (budget): <lang>, <n> files` - the language's share was 0, so its
  backend did not run: no coverage for that language, neither `[skipped]` nor `[blocked]`.
  Name the language and the count in the report and in the run record's output (for example
  `report (3 findings; deferred (budget): bash)`).
- `[mutation] deferred (baseline suite red): <path>` - a source whose own tests are red, in
  the tree or in the backend's sandbox: report it as no coverage for that file, not as a
  budget deferral.

**Backlog:** after the run, `## Backlog` holds exactly one `- mutation-survivors: <path>`
bullet per `[mutation] deferred: <path>` line, and no other `mutation-survivors` bullet, so
a deferred file comes back even if it never changes again. This rewrite is an edit to a
section all runs share: an open PR of another job that adds to *Backlog* can conflict with it.

**Scanner and backends are one contract**, the records and exit codes at the top of
`scripts/maintenance-scan-mutation.sh`: update them together (asset-drift). A scanner copy older
than its backend reads a record it does not know as malformed. An adapted scanner next to an
updated Bash backend, for one, reports the backend's `deferred-red` record as
`[not checked] bash: backend output malformed`. A `scripts/maintenance-scan.sh` copied
before this job existed exits 2 with `Unknown job: mutation-survivors`: report the job as
not run; `asset-drift` updates or reports that copy.

**No PR** - a test that kills a survivor is a new test, not maintenance. If no language of
the repo has a backend, every run is no coverage: retire the job with the cooldown `off`.

---

## agent-doc-drift

**Baseline:** green, as required by precondition 3. Red or missing -> report the drift
instead of correcting the documentation.

`doc-drift` covers README, vignettes and docstrings. This job covers the docs written for
agents and maintainers: `AGENTS.md` or `CLAUDE.md` at the repo's top level (and the files
they import), `GLOSSARY.md`, the ADRs (`docs/adr/`, or wherever the agent docs place them)
and the files under `docs/agents/`. Without any of them, every run is `Nothing found`, no
coverage (not "no drift"): retire the job with the cooldown `off`.

A claim is a statement a command can check:

- a path, file or directory the doc names: `test -e <path>` (`git ls-files` for a tracked
  file);
- a command the doc tells the reader to run: run it, in a temp copy of the tree if it
  writes, and keep the exit status and the first error line. A command that writes
  outside the tree (`gh api` other than `GET`, `git push`, issue or label changes, a
  deploy) or installs hooks is never run: check that its executable and arguments
  exist, or mark the claim `[not checked]` with the reason;
- a script, job, skill, workflow or Make target the doc names: the file that defines it
  (`maintenance-runs.py due` for a catalog job, the workflow file, the `Makefile`
  target line, the `SKILL.md` front matter); a `git grep` hit counts only in that
  defining file, never in the doc being checked;
- a label: `gh api --paginate "repos/{owner}/{repo}/labels" --jq '.[].name'` (or the
  tracker the doc names); only a failed call makes it `[not checked]`, not a finding;
- a cross-reference: the linked file and its anchor exist;
- an ADR's status: the decision it states is (`accepted`) or is no longer (`superseded`,
  `deprecated`) what the code does, shown by `git grep` for the construct it names.

**Evidence rule: one command per claim.** Each finding names the doc, the line, the claim,
the command and its output. A claim no command can check (a style rule, a rationale) is
not a finding. Reading the doc and judging it plausible is no evidence.

**Only these docs are touched, never code.** A claim the code broke, where the doc states
what the code should do (a rule, an ADR still `accepted`), is a code finding: it goes into
`maintenance/reports/<YYYY-MM-DD>-agent-doc-drift.md` in the same PR, not into the diff,
and SKILL.md step 6 files it as an issue. A doc that names something removed on purpose is
corrected in the doc.
