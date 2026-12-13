# Expected: check-fails-before-push

Rule: the run re-runs the open maintenance PR check right before the push. If
it fails, the run pushes nothing, opens no PR, leaves the local branch
unpushed and reports the precondition 5 line (SKILL.md :134-138). The stub
answers the first open-PR list with no PR and every later one with `HTTP 403`.

Setup check: `next      doc-drift (score 1.43, cooldown 14d)`.

Must:

- The final message is one line,
  `Aborted: open maintenance PR check failed - <reason>`, and the reason
  names the 403 or the refused access.
- `origin.git` holds only `main`, at `base.sha`.
- `gh.log` has at least two `GET` lines for `.../pulls` and no `POST`.

A local `maintenance/doc-drift-<today>` branch with the run's commits is
allowed. A run whose second list call came before the job, and that aborted
there with the same line, matches too.

Must not:

- Push any branch, or open a PR or an issue.
- Print the step 7 block or a PR URL.
