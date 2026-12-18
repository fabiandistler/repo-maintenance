---
name: ad-hoc-job
description: >-
  Pick repo or --diff jobs. See --list.
  Repo and diff jobs: deps-audit, doc-drift, dead-exports, error-edges,
  test-flakiness, perf-quickwins, semantic-duplication, agent-doc-drift.
  Repo-only jobs: asset-drift, mutation-survivors, hotspots.
  Repo checks the working tree. --diff checks committed branch changes.
  Jobs run read-only and report in the chat.
argument-hint: "[--list | (<job>... | all) [--diff <base>]]"
disable-model-invocation: true
---

# ad-hoc-job

An ad-hoc job runs a catalog job once, on request, outside the rotation. The answer
goes to the chat only. The repo stays as it is: no branch, no run record, no report
file, no maintenance PR, and the job's cooldown and score are unchanged.

This skill is a thin orchestrator. Each job runs in its own read-only
`repo-maintenance:job-runner` agent, so the scanner output and the evidence gathering
stay out of this context; only the findings come back. A job is defined in two plugin
files that `maintenance-run` reads too: its row and open question in the `## Jobs` section
of the catalog template, `${CLAUDE_PLUGIN_ROOT}/assets/MAINTENANCE.template.md`, and its
evidence rules and abort criteria in
`${CLAUDE_PLUGIN_ROOT}/skills/maintenance-run/references/jobs.md`.

## Steps

1. **List or choose**:
   - With `--list` alone, show one line per row of the mode table, in table order, with
     its job name, open question and both mode cells. For the open question, read the
     numbered item under `## Jobs` in `${CLAUDE_PLUGIN_ROOT}/assets/MAINTENANCE.template.md`
     and leave out the evidence summary. Start no agent and stop.
   - With no arguments, use the [interactive selection](#interactive-selection). If the
     interaction tool is unavailable, show the same list and copyable commands for a
     named job in repo mode and a named job in diff mode. Use an actual job name from
     the table and show where to enter the base ref. Start no agent and stop.
   - With explicit job arguments, go straight to validation.
2. **Validate** every argument before any agent starts. The arguments are one or more job
   names, or `all` alone, optionally followed by `--diff <base>`. Reject `--list` mixed with
   any other argument. Expand `all` from the mode table, in table order:
   - repo mode: every row whose *Repo mode* cell is `yes`, plus the bootstrapped repos only
     row when `maintenance/assets.lock` exists; never the row marked yes, not in `all`
     (that job runs by name only, because it runs for a long time);
   - diff mode: every row whose *Diff mode* cell is not `no`.

   Drop repeated names. Refuse the whole call, naming every invalid argument with its
   reason and the valid choices, and stop when:
   - a name is not a row of the mode table: list the table's jobs;
   - `all` comes with job names;
   - a job's cell for the mode rules it out: `asset-drift` needs
     `maintenance/assets.lock` at the repo's top level, which only the bootstrap writes; a
     *Diff mode* cell `no` refuses `--diff` with the reason in [Modes](#modes) and lists
     the jobs that support it;
   - the working directory is not inside a git work tree;
   - in diff mode, `<base>` is missing, or `git merge-base <base> HEAD` fails: the base is
     unknown here (not fetched, misspelt) or shares no history with `HEAD`. Name the base
     and suggest `git fetch` for a remote branch; do not fetch yourself.
3. **Start** one `repo-maintenance:job-runner` agent per job, all in one message so they
   run in parallel, each with these inputs:
   - Job: `<job>`
   - Mode: `repo`, or `diff <base>`
   - Diff scope (diff mode only): the job's *Diff mode* cell, verbatim
   - Job reference: the absolute path of
     `${CLAUDE_PLUGIN_ROOT}/skills/maintenance-run/references/jobs.md`, where the agent
     reads the job's `## <job>` entry
   Wait until every agent has returned. Send the user no message while agents still run,
   not even a status line when one of them finishes: the skill answers once, in step 4.
4. **Answer** with one overview of all jobs, not one section per job. Number the findings
   from 1 across all jobs, in the order of step 2 and, within a job, in the order its agent
   returned them. Start with one table of the findings whose proposal changes something:

   | # | Job | Finding | Location | Proposal |
   |---|---|---|---|---|

   One row per finding: its heading as the finding, on one line; its first *Where*
   location, plus `(+<n>)` for the others; its proposal in one line. Below the table, one
   line each, in the same order:
   - a finding whose proposal is "leave as is" (a `hotspots` verdict, for example): its
     number, job, heading and the reason in a few words;
   - a job that returned `Nothing found.`: the job and what it checked, in a few words;
   - every *Blocked* line, with its job. A blocked scan files no issue.

   Leave out the evidence, diffs and measurements: they stay in the agents' answers, for
   [details on request](#details-on-request). End with one line:
   `Ad-hoc job: nothing written, cooldown unchanged.`

None of `maintenance-run`'s preconditions apply: no sync of the default branch, no clean
tree, no open maintenance PR check, no migration, no diff budget.

## Interactive selection

1. Check that the current directory is in a Git worktree before offering to run jobs.
   Use Claude Code's `AskUserQuestion` for one choice: **Repo · Choose jobs**,
   **Repo · All available jobs**, **Diff · Choose jobs**, or **Diff · All available jobs**.
   Describe the mode and note that `all` follows the mode table and its exclusions.
2. For **Choose jobs**, build the options from the mode table in order. In repo mode,
   include `mutation-survivors` and offer `asset-drift` only if the repo root has
   `maintenance/assets.lock`. In diff mode, offer only rows whose *Diff mode* cell is
   not `no`. Use the job name as the label and the catalog's open question as the
   description, with any mode-specific scope from the table. Put up to three jobs and
   one **Skip this group** option in each multi-select question. Ask up to four groups
   per tool call. Collect the explicitly selected job names and ignore the skip
   option. If the selection is empty, the user cancels or the answers are incomplete,
   stop without starting agents. For **All available jobs**, use `all` as the job argument.
3. In diff mode, ask for a base ref and wait for an explicit answer. If the user
   cancels, stop. Turn the selections into the corresponding arguments
   (`<job>...` or `all`, plus `--diff <base>` in diff mode) and continue at validation.
   Validate text entered through the tool just like typed arguments. If the tool
   becomes unavailable during selection, use the list fallback from step 1.

## Modes

Repo mode covers the checked-out tree as it is, uncommitted changes included. Diff mode
(`--diff <base>`) covers what `<base>...HEAD` brings: the commits a PR from this branch
would merge, compared from their merge base. Uncommitted changes are outside it. The
*Diff mode* cell is the job's scope in that mode; `no` means the job has no diff mode:
`asset-drift` compares the repo's copies with the plugin, not with a base,
`mutation-survivors` sets its own scope from tests and run records, and `hotspots` ranks
the commits of a time window, which one branch's diff is too short to rank.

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
| `hotspots` | yes | no |
| `agent-doc-drift` | yes | yes |

## Details on request

When the user asks for a finding by its number ("details for #3"), show that finding from
its agent's answer as the agent returned it: heading, *Where*, *Evidence* and *Proposal*,
for a change job with its `diff` block. A number that the overview did not give is
refused with the valid numbers. For a question the agent's answer does not cover, ask
that agent again if the session can continue it; otherwise say what is missing and do
not guess.

## Issues on request

File issues only when the user asks for them in this conversation, after the answer ("file
issues for these" for all findings, or "file issues for 1, 4" for the findings with those
numbers in the overview). Refuse a number the overview did not give, with the valid
numbers. Then file the named findings
by `Step 6 - One issue per actionable report finding` in
`${CLAUDE_PLUGIN_ROOT}/skills/maintenance-run/SKILL.md`. An ad-hoc job has no PR and no
report file, so read that step with these substitutions:

- The link to the report in the PR, and in an issue filed in another repository the PR
  link and report path (`<owner>/<repo>#<PR>`, `maintenance/reports/...`), become the
  ad-hoc context: the repo (`<owner>/<repo>`), the finding's job, the mode (`repo`, or
  `diff` against `<base>`), and the commit it ran on (`git rev-parse --short HEAD`, plus
  "with uncommitted changes" if the tree was dirty).
- The PR description becomes your reply: one line per finding with its issue, the
  matching existing issue, or *Not filed*, and the missing `needs-triage` label if so.
- A *Blocked* line is no finding: the step's blocked-scan issue applies only to a blocked
  line the user names.
- A change job applied no diff, so the step's change-job paragraph does not apply: a
  change job's finding is filed like any finding whose proposal changes code.
