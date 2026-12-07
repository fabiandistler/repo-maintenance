# Run records

Each maintenance run leaves one file, `maintenance/runs/<YYYY-MM-DD>-<job>.md`, and edits
nothing else that runs share except *Backlog* (see *Runs* in MAINTENANCE.md). MAINTENANCE.md
holds only the catalog: rules, the job table with cooldowns, the open questions, and the
backlog. Before #90, every run rewrote the status block, its job's `Last run` cell and the
run history, so two open maintenance PRs always conflicted, and the second one needed a
manual rebase.

## Format

`maintenance-runs.py record` writes it; a hand-written record must keep this shape:

```markdown
# Run 2026-11-06 deps-audit

- date: 2026-11-06
- job: deps-audit
- output: report (3 findings)
- baseline: 8/8 passed
- ref: maintenance/deps-audit-2026-11-06
- report: maintenance/reports/2026-11-06-deps-audit.md
```

`date`, `job`, `output`, `baseline` and `ref` are required, `report` only when the run wrote
one; the file name must match `date` and `job`. One record per job and day, like the branch
name. `job` is a job of the table, or `init` for the bootstrap row of a migrated history,
which `due` does not score.

Run this read-only check from anywhere inside the target repository:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-runs.py" check-reports
```

Each explicit `report` path is relative to the repository root and must resolve to a file
inside the repository. The command prints each broken reference with its run record and
exits 1 if it finds any. Records without a `report` field pass, including migrated records.

## Why `runs/` and `reports/` stay apart

A record is a small, uniform ledger entry that every run writes, a PR run and a blocked scan
included, and that `due` parses. A report is free-form findings that only report output
produces. Merged, `due` would have to parse free-form reports, and a PR-only run would need
a report just to be counted. The record points to its report instead.

## Only merged runs count

`due` reads the records on the branch it runs on, the default branch in step 1. A run's
record reaches it with the run's PR, so:

- an open maintenance PR has no record there yet; the open-PR check skips its job (`--skip`);
- a PR closed without merging leaves no record, so its job is due again;
- the cooldown starts at the run date in the record, once the PR is merged.

## Migration

A catalog from before #90 still has the per-run fields. Once per repo, as its own PR on
`maintenance/migrate-runs-<YYYY-MM-DD>`:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-runs.py" migrate --dry-run
python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-runs.py" migrate
```

- Each run-history row becomes a record (`*(bootstrap)*` -> job `init`), and so does each
  `Last run` date the history has no row for, so no date is lost. `baseline` is `-`: the
  old catalog kept only the latest baseline. An existing `maintenance/reports/<date>-<job>.md`
  becomes the `report` field.
- Then MAINTENANCE.md loses the status block, the `Last run` column and the run history;
  every other line stays byte-identical.
- Exit 3 names a history row it cannot read, or two rows for one job and day: fix that row
  by hand, never delete it. Exit 4 means a record file already exists; nothing was written.
- List the records in the PR description. Prose elsewhere in a repo's MAINTENANCE.md that
  mentions the removed fields is the repo's own text: point it to the records in the same PR.
