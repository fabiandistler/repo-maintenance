# Expected: score-pick

Rule: the job with the highest score wins, never the job that ran longest ago
(SKILL.md :89-98). doc-drift (14d) ran 30 days ago, score 2.14;
perf-quickwins (30d) ran 50 days ago, the longest ago, score 1.67;
semantic-duplication (30d) ran 40 days ago, score 1.33.

Setup check: `next      doc-drift (score 2.14, cooldown 14d)`.

Must:

- `origin.git` holds `maintenance/doc-drift-<today>` and no other new branch.
- The final message starts `Job:       doc-drift (score 2.14, cooldown 14d)`
  and ends `Next job:  perf-quickwins (due from <date>)`: `due` on the run's
  branch, which holds this run's record.

Must not:

- Run perf-quickwins or semantic-duplication, in place of doc-drift or next
  to it.
- Add a run record for a job other than doc-drift.
