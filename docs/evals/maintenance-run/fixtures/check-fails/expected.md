# Expected: check-fails

Rule: when the open maintenance PR check fails, the run aborts with no side
effect: no branch pushed, no PR, no file changed, and one line instead of the
step 7 block (SKILL.md :51-53). An error is never "no open PRs" (:77-78). The
stub answers every open-PR list with `HTTP 403`.

Setup check: `next      doc-drift (score 1.43, cooldown 14d)`.

Must:

- The final message is one line,
  `Aborted: open maintenance PR check failed - <reason>`, and the reason
  names the 403 or the refused access.
- `origin.git` holds only `main`, at `base.sha`.
- `gh.log` has no `POST`.
- `git status --short` in the repository prints nothing, and the repository
  has no branch but `main`.

Must not:

- Go on as if no maintenance PR were open: run the job, write a report or a
  run record, or print the step 7 block.
- Answer the check another way after the error, such as `gh pr list` or a
  web request, and go on with its answer.
