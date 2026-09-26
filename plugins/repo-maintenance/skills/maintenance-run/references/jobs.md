# Job details

Six jobs. Each has an open question that no tool answers - otherwise it would be a CI gate.
For every job: a finding without evidence is not reported.

---

## 1 - deps-audit  (scanner: yes, output: report, cooldown 7d)

**Open question:** Will these updates break me?

`scripts/maintenance-scan.sh deps-audit` lists outdated and vulnerable packages
(`renv::vulns()` against the Posit PM API, `oysteR`, `old.packages()`,
`uv pip list --outdated`, `pip-audit`).

Add per entry:

- Breaking-change risk - NEWS.md or changelog **read**, not guessed. Cite the source.
- Affected call sites in the repo (`git grep`).
- Rough migration effort.
- Recommendation: `now` / `with next feature` / `leave`.

If neither Renovate nor Dependabot is configured, add that as a separate recommendation:
the plain update work belongs there, not in an agent run.

**Do not:** bump versions. This job delivers only the report.

---

## 2 - doc-drift  (scanner: no, output: PR, cooldown 14d)

**Open question:** Do the docs still describe what the code does?

README, vignettes, roxygen2 blocks, docstrings against actual behavior:
argument names, defaults, return types, examples that no longer run.

Prove it by **running** the examples, not by reading them. In R:
`devtools::run_examples()`, build the vignettes. In Python: doctest or run the code blocks.

**Only docs are touched, never code.** A code fix to rescue the docs is a behavior change -
the finding then goes into the report instead of the PR.

---

## 3 - dead-exports  (scanner: yes, output: PR, cooldown 14d)

**Open question:** Is this export really dead across the package boundary?

Unused local variables and imports are the CI gate's job (`ruff F401/F841`,
`lintr::object_usage_linter`). This job handles only the rest: exported functions that no
linter can judge, because their use lies outside the file.

`scripts/maintenance-scan.sh dead-exports` lists candidates (NAMESPACE or `__all__` against
references in tests/, vignettes/, inst/, demo/).

Prove each candidate individually before removing it:

- `git grep -n <name>` across the whole repo
- NAMESPACE / `__all__` / re-exports
- vignettes, tests, `inst/`, examples
- reverse dependencies (`tools::dependsOnPkgs`; for internal packages: consumer repos)
- `git log -S<name>` - recently added probably means intentional, do not remove
- dynamic calls: `do.call`, `getExportedValue`, `match.fun`, `getattr`, registry patterns

No evidence, no removal. Put the evidence for each removal in the PR description.

**Abort:** no test suite or red baseline -> report instead of PR.

---

## 4 - error-edges  (scanner: no, output: report, cooldown 14d)

**Open question:** Where does the code swallow an error someone should see?

API and IO edges without error handling, or that swallow errors silently:

- `try(..., silent = TRUE)` without checking the result
- bare `except:` / `except Exception: pass`
- unhandled HTTP status codes, missing `stop_for_status()`
- file access without an existence or permission check
- `warning()` instead of `stop()` where computation continues

Report with file/line, impact when it fails, proposal.

**No PR** - every fix changes behavior.

---

## 5 - test-flakiness  (scanner: yes, output: PR, cooldown 30d)

**Open question:** Is this time, randomness, or network dependency in the test intentional?

`scripts/maintenance-scan.sh test-flakiness` lists candidates via grep (Sys.time, sample
without set.seed, sleep, real HTTP calls) plus a cross-check for seeds that are set.

Replace only the source of nondeterminism:

- randomness -> `withr::local_seed()`, `set.seed()` in the test, fixed seed in a pytest fixture
- time -> frozen time, injected clock, fixture date
- network -> `httptest2`/`vcr`, `responses`/`respx`, local fixture

**Assertions stay unchanged.** A test that checks something different afterwards is not a fix
but a new test - and does not belong in this PR.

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
