# Repo maintenance

The plugin keeps target repos healthy: a catalog of recurring maintenance jobs,
and a CI gate that blocks what a tool can decide on its own.

## Language

**catalog**:
The `MAINTENANCE.md` of a target repo: its rules, a table of jobs with their cooldowns, each job's open question, and the backlog.
_Avoid_: catalogue, job list

**job**:
A recurring maintenance task in the catalog, defined by an open question.
_Avoid_: task, check

**open question**:
What a job answers that no tool decides on its own, such as "will this update break me?". A question a tool decides belongs in a gate.
_Avoid_: goal, purpose

**scanner**:
The script that runs first in a job and lists candidates without judging them: `maintenance-scan.sh`, or `maintenance-assets.py check` for `asset-drift`.
_Avoid_: pre-stage, linter

**blocked check**:
A scanner check that ran on nothing because a tool is missing or a source is unreachable. The scanner exits 6, and the run delivers a report.
_Avoid_: skipped check (a skipped check does not apply to the repo)

**cooldown**:
The days a job waits after its newest run record before it is due again.
_Avoid_: interval, frequency

**score**:
Days since a job's newest run record divided by its cooldown. A job is due at a score of 1 or more; the highest score wins.
_Avoid_: priority

**retired job**:
A job whose cooldown is `off`: never due, with its row kept so `asset-drift` does not append it again.
_Avoid_: deleted job, disabled job

**run**:
One execution of the `maintenance-run` skill: at most one due job, delivered as one maintenance PR.
_Avoid_: maintenance cycle

**ad-hoc job**:
A catalog job executed once on request, outside the rotation, with `/ad-hoc-job`. Its findings go only to the chat: no run record, no maintenance PR, and the job's cooldown is unchanged. It is a way of executing a job, not a kind of job.
_Avoid_: spot check, ad-hoc run (a run always ends in a maintenance PR)

**repo mode**:
An ad-hoc job examines the current working tree, including uncommitted changes.

**diff mode**:
An ad-hoc job examines committed changes since the branch and its chosen base diverged, within the job's diff scope.

**maintenance PR**:
The one pull request a run opens, on `maintenance/<job>-<YYYY-MM-DD>`, holding a change, a report, or both, and the run record.
_Avoid_: maintenance branch (names only its head)

**report**:
The findings a run writes to `maintenance/reports/<YYYY-MM-DD>-<job>.md` instead of fixing them. Each actionable finding is filed as one issue.
_Avoid_: audit, log

**run record**:
The file `maintenance/runs/<YYYY-MM-DD>-<job>.md` a run adds. It reaches the default branch only with its merged maintenance PR, and only merged records count for the score.
_Avoid_: run log, history entry

**bootstrap**:
The first `/maintenance-run` in a repo without `MAINTENANCE.md`. It opens one setup PR on `maintenance/init-<YYYY-MM-DD>` and runs no job.
_Avoid_: install, init run

**asset**:
A plugin file the bootstrap copies into a target repo, such as the scanner, a helper script or a CI gate.
_Avoid_: template (names only the catalog's source)

**asset lock**:
`maintenance/assets.lock`: one row per copied asset with its source, plugin commit and SHA-256. `asset-drift` compares the copies against later plugin versions through it.
_Avoid_: lockfile (names a package manager's file)

**instruction file**:
A file a coding agent loads as trusted guidance without a human approving it each time.
_Avoid_: prompt file, config file

**invisible character**:
A code point that renders without a visible glyph and so can carry text a reviewer does not see.
_Avoid_: hidden character, zero-width character (names only one subset)

**gate**:
A CI job that blocks a pull request on a question a tool decides on its own.
_Avoid_: check (names any CI step), guard

**guard**:
A test that pins the shape of a gate or workflow, so a change that weakens it turns red.
_Avoid_: gate, lint

**survivor**:
A mutant the full baseline suite does not detect.
_Avoid_: surviving mutant, live mutant, uncovered mutant (names a mutant the tool never ran against tests)

**equivalent mutant**:
A mutant whose behavior no test could tell apart from the original's.
_Avoid_: false positive, harmless mutant

**assertion kill**:
A mutant detected because a test assertion fails.
_Avoid_: kill (when the kind matters), detection

**crash kill**:
A mutant detected because the code under test errors before any assertion fails.
_Avoid_: error kill, runtime error

**test gap**:
A behavior no test pins, shown by a survivor that is not an equivalent mutant.
_Avoid_: real survivor, coverage gap (names lines never run, not behavior never asserted)

**test theme**:
A group of test gaps that one new test would close.
_Avoid_: finding group, cluster
