---
name: ad-hoc-job
description: >-
  Runs a named job of the repo-maintenance catalog right now, read-only, and answers in
  the chat: no branch, no PR, no run record. Works in any repo, with or without
  MAINTENANCE.md. Use when asked to run a maintenance job on request, or for a check such
  as "where does this code swallow errors?" or "does this logic already exist?".
argument-hint: "<job>"
---

# ad-hoc-job

An ad-hoc job runs one catalog job once, on request, outside the rotation. The answer
goes to the chat only. The repo stays as it is: no branch, no run record, no report
file, no maintenance PR, and the job's cooldown and score are unchanged.

This skill is a thin orchestrator. The job itself runs in a read-only
`repo-maintenance:job-runner` agent, so the scanner output and the evidence gathering
stay out of this context. The job definitions live in one place,
`${CLAUDE_PLUGIN_ROOT}/skills/maintenance-run/references/jobs.md`, which
`maintenance-run` reads too.

## Steps

1. **Validate**, before any agent starts. The argument is exactly one job name. Refuse,
   with the reason and the valid choices, and stop when:
   - the name is not a row of the mode table: list the table's jobs;
   - the job's *Repo mode* cell rules the repo out: `asset-drift` needs
     `maintenance/assets.lock` at the repo's top level, which only the bootstrap writes;
   - the working directory is not inside a git work tree.
2. **Start** one `repo-maintenance:job-runner` agent with these three inputs:
   - Job: `<job>`
   - Mode: `repo`
   - Job reference: the absolute path of
     `${CLAUDE_PLUGIN_ROOT}/skills/maintenance-run/references/jobs.md`
3. **Answer** with the agent's findings as it returned them: heading, location, evidence
   and proposal per finding, or its explicit `Nothing found.` with what it checked. Keep
   its *Blocked* lines; a blocked scan files no issue. End with one line: `Ad-hoc job:
   nothing written, cooldown unchanged.`

The job runs on the tree as it is: the checked-out branch, uncommitted changes included.
None of `maintenance-run`'s preconditions apply: no sync of the default branch, no clean
tree, no open maintenance PR check, no migration, no diff budget.

## Modes

Repo mode covers the checked-out tree. Diff mode (`--diff <base>`, changes in
`<base>...HEAD`) is not available yet; refuse it with that reason.

| Job | Repo mode | Diff mode |
|---|---|---|
| `deps-audit` | yes | changed deps only |
| `doc-drift` | yes | yes |
| `dead-exports` | yes | yes |
| `error-edges` | yes | yes |
| `test-flakiness` | yes | changed tests only |
| `perf-quickwins` | yes | yes |
| `semantic-duplication` | yes | new code vs existing |
| `asset-drift` | bootstrapped repos only | no |
| `mutation-survivors` | yes, not in `all` | no |
