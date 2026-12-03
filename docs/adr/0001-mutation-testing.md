# ADR 0001 · Mutation testing in repo-maintenance

Status: Accepted

## Context

The [Wayfinder map for mutation testing](https://github.com/fabiandistler/repo-maintenance/issues/165)
required a hand run showing test gaps before adding a catalog job. A surviving mutation
needs judgment: it may expose a test gap or be an equivalent mutant. The hand runs also
showed that tool-reported kills can include crashes and timeouts.

## Decision

| Target | Decision and implementation | Hand-run evidence |
| --- | --- | --- |
| R | Go. [Support R mutation testing with muttest](https://github.com/fabiandistler/repo-maintenance/issues/237). | On `fmisc`, 59 mutants in 3.6 min with file-scoped tests. There were 22 assertion kills, 17 errors and 20 survivors, of which 16 showed test gaps and four were equivalent. The full suite gave the same classifications in 17.4 min. [R hand run](https://github.com/fabiandistler/repo-maintenance/issues/171) |
| Python | Go with AST annotation filtering and separate assertion and crash counts. [Support Python mutation testing with cosmic-ray](https://github.com/fabiandistler/repo-maintenance/issues/238). | On the run-record due logic, 312 mutants in 23.5 min. There were 107 assertion kills, 131 crash kills and 74 survivors, of which 25 showed test gaps and 49 were equivalent. The full suite confirmed all 74 survivors. [Python hand run](https://github.com/fabiandistler/repo-maintenance/issues/168) |
| Bash/Bats | Go with full-suite verification and an unattended toolchain check. [Support Bash mutation testing with bashtion and Bats](https://github.com/fabiandistler/repo-maintenance/issues/239). | On the maintenance scanner, 119 mutants in 155 s with four workers. The initial result was 95 kills, 24 survivors, zero timeouts and zero errors. A rerun without coverage shortcuts killed two of those 24. The remaining 22 included 17 test gaps and five equivalents. [Bash hand run](https://github.com/fabiandistler/repo-maintenance/issues/169) |
| Gates | Go for a guard on this repo's gate and shipped templates. No-go for a catalog job in target repos. [Guard the blocking shape of the shipped gate templates and this repo's own gate](https://github.com/fabiandistler/repo-maintenance/issues/200) was implemented in the [merged gate-guard PR](https://github.com/fabiandistler/repo-maintenance/pull/207). | Of 78 hand mutations, 45 turned a guard red and 33 stayed green, with zero errors at roughly 0.2 s per mutant. The shipped templates accounted for 31 mutations and only four turned their guard red. [Gate hand run](https://github.com/fabiandistler/repo-maintenance/issues/170), [gate decision](https://github.com/fabiandistler/repo-maintenance/issues/183) |
| Skills | No-go. The eval suite prerequisite remains unmet. | The GitHub-hosted and WSL probes did not provide a writable eval workspace. The follow-up Oracle Linux probe stopped at login before exercising Bash. The suite has no full baseline, mutant kills or measured cost per mutant. [Runner probe](https://github.com/fabiandistler/repo-maintenance/issues/195#issuecomment-7255628754), [maintainer's resolution](https://github.com/fabiandistler/repo-maintenance/issues/197#issuecomment-7373998294) |

R, Python and Bash share [one scanner-backed report job, `mutation-survivors`](https://github.com/fabiandistler/repo-maintenance/issues/236).
It runs on a 30-day cadence and caps a run at 300 mutants. It takes changed source files
and sources matched to changed tests, giving priority to work deferred to Backlog. The
scanner tests mutations in temporary copies after checking the unmutated test suite. It
counts assertion kills, crash kills, timeouts and tool errors separately and reports only
full-suite survivors as findings. The run groups confirmed test gaps by test theme and files
them through the existing triage path. The maintenance PR carries the report and run record.
[Job shape](https://github.com/fabiandistler/repo-maintenance/issues/182#issuecomment-7126434015)
and [scanner contract](https://github.com/fabiandistler/repo-maintenance/issues/186#issuecomment-7142877607).

## Options considered

- Tool-specific jobs would spend three catalog slots on the same question.
- A mutation-score threshold would treat equivalent mutants and tool failures as a quality signal.
- An edit-loop hook would impose minutes of work on routine edits.
- A catalog job for gate mutations would lack a shipped guard in target repos. This repo
  exercises its guard in CI, where it can report a concrete regression.

## Consequences

Full-suite survivor verification costs extra test time. The scanner uses reviewed,
exact tool pins and temporary installs. An unavailable tool or failed sanity check leaves
that language unmeasured for the run. Bash uses an environment-provided pin if the
unattended scanner install is blocked. Python's annotation filter can hide a gap where
annotations affect runtime behavior, so the report exposes the filter count. [Toolchain decision](https://github.com/fabiandistler/repo-maintenance/issues/187).
