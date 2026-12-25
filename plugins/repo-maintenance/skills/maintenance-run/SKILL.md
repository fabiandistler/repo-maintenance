---
name: maintenance-run
description: >-
  Runs exactly ONE due maintenance job from the MAINTENANCE.md catalog in a repo and delivers
  the result as a report or a small PR on a maintenance branch. Picks the job by relative
  overdueness, keeps the diff under 300 lines, and never changes the repo's own behavior. Sets up
  MAINTENANCE.md, the scanner, and the CI gate if the repo does not have them yet.
  Use this skill for "maintenance", "maintenance run", "run the next maintenance job",
  "next due maintenance job", "MAINTENANCE.md", "repo hygiene" - and when a scheduled task
  triggers a maintenance run for a repo. A job executed now, read-only, with findings in
  the chat and no PR, is an ad-hoc job: ad-hoc-job. Setting up git hooks on their own is prek-hooks.
disable-model-invocation: true
---

# maintenance-run

One run = one job = one PR. Anything else is a bug in this skill.

## Scope: what belongs in the catalog at all

A job belongs here only if a question is still open after the tools have run.
If a linter or scanner finds the problem completely, it belongs in the CI gate, not in an
agent run - a job that finds nothing when CI is green only burns rotation slots. Retire such
a job in the repo's `MAINTENANCE.md` with the cooldown `off`; deleting its row makes
`asset-drift` append it again.

The four layers (CI gate, CI report, scanner, catalog) and what each decides, with examples,
are in `${CLAUDE_PLUGIN_ROOT}/README.md`, section "The dividing line"; this skill is the
catalog layer.

If someone asks to add a job that a tool answers conclusively: decline and propose the
CI rule instead.

## Preconditions - on violation, abort and report

1. Git repo, clean working tree, on the up-to-date default branch. Run
   `"${CLAUDE_PLUGIN_ROOT}/skills/maintenance-run/references/sync-default-branch.sh"`
   without asking: on a clean tree it leaves any other branch (often one an earlier run left
   checked out) for the default branch, fast-forwards it and prints one line saying so; show
   that line. A non-zero exit (4: dirty tree) is a violation; its message is the reason.
2. `MAINTENANCE.md` exists. Checked BEFORE precondition 3. If not: bootstrap (read
   `references/bootstrap.md` and follow it) and STOP THERE.
3. Baseline recorded: `R CMD check` or `pytest` BEFORE the run. Note the status.
   Red or missing baseline -> report jobs only, with no code or documentation corrections.
   Record doc-drift and agent-doc-drift findings in a report; report artifacts and catalog
   updates still follow step 5. Step 6 decides which of these findings become issues.
   Evaluated after precondition 2: the bootstrap is allowed on a red or missing baseline
   because it changes no package code, and the baseline status goes into the bootstrap PR
   description.
4. The catalog has no per-run fields left (no `Last run` column, no run history, no status
   block). If it has: this run is the migration to run records (below), one PR, then STOP.
5. The open maintenance PR check (below) succeeds. If it fails, abort with no side effect:
   no branch pushed, no PR, no file changed. Report one line instead of the step 7 block:
   `Aborted: open maintenance PR check failed - <reason>`.

## Migration to run records (once per repo)

Branch `maintenance/migrate-runs-<YYYY-MM-DD>`, one PR, then stop. Follow *Migration* in
`references/run-records.md`, which also defines the record format.

## Open maintenance PR check

Operation: list the repo's open PRs whose head branch starts with `maintenance/`. The job of
such a PR is its branch name between `maintenance/` and the trailing `-<YYYY-MM-DD>`.

Use the GitHub MCP tools if the session has them; otherwise `gh api` against the REST
pulls endpoint (`gh` fills `{owner}/{repo}` from the clone's remote):

```bash
gh api --paginate "repos/{owner}/{repo}/pulls?state=open&per_page=100" \
  --jq '.[] | select(.head.ref | startswith("maintenance/")) | .head.ref'
```

- Follow every page, with the MCP tools too. The default page size cuts the list short.
- Filter on the head ref yourself; REST pull listing does not take GitHub's search syntax.
- Avoid `gh pr list`: it is GraphQL-backed and fails with HTTP 403 in sessions where
  GitHub's GraphQL endpoint is blocked.
- An empty list counts only from a call that succeeded on every page. An error, a 403,
  missing auth, or a page not fetched means the check failed, never "no open PRs".

## Step 1 - Pick the job

On the default branch, pass the jobs with an open maintenance PR (precondition 5) and take
the `next` line:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-runs.py" due --skip <jobs with an open PR>
```

It computes `score = (today - last_run) / cooldown_days` per job of the table, `last_run`
being the job's newest record in `maintenance/runs/`. Never run -> infinite; highest score
wins, ties go to catalog order; score < 1 -> not due. A job whose cooldown is `off` is
retired and never due. Only merged runs count (`references/run-records.md`). Do not compute
the score by hand.

- No job due (`next none`) -> report that and stop. A run with no due job is a successful run,
  not a reason to go looking for something.

Never take the job that ran longest ago in absolute terms: a 7-day job would take every slot.

## Step 2 - Run the job

The job's open question is its numbered item under `## Jobs` in the repo's `MAINTENANCE.md`.
Before running the job, read its `## <job>` entry in `references/jobs.md` and any linked
job reference for evidence requirements and abort criteria.

If the job has a scanner, run it first and do NOT search yourself; on exit 6 (a check was
blocked) deliver as under *Blocked scan* in step 5:

```bash
scripts/maintenance-scan.sh <job>
```

`asset-drift` is the exception: its scanner compares the repo's copies with the installed
plugin, so it runs from the plugin:
`python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" check --ci <github|azure|none>`.

## Step 3 - Diff budget

A diff over 300 lines is not delivered. Lines are insertions plus deletions, as
`git diff --shortstat` reports them. Implement the most valuable subset and put the rest
under *Backlog* in MAINTENANCE.md. A large maintenance PR does not get read, so it does not
get merged.

The budget applies to maintenance jobs. The bootstrap PR is exempt for vendored files copied
unchanged from `assets/` or by setup-hooks.sh (`scripts/hooks/check-file-tokens.sh`), and
for `maintenance/assets.lock` (leave them out of its count with `:(exclude)` pathspecs);
repo-specific edits inside the PR still count.

## Step 4 - Verify behavior

For every PR with a code change, run `R CMD check` or `pytest` again. The status must match
the baseline. Any difference -> discard the change and deliver the finding as a report.

## Step 5 - PR and status update

Re-run the open maintenance PR check immediately before pushing the branch, not only in
step 1: another run or a person may have opened a PR for this job since. If it now lists one
for this job, or the check fails, abort: push nothing, open no PR, leave the local branch
unpushed, and report one line naming the reason (`Aborted: open maintenance PR for <job>
appeared during the run`, or the precondition 5 line).

Branch `maintenance/<job>-<YYYY-MM-DD>`, one PR, also for report-only jobs. Open the PR: use
the GitHub MCP tools if the session has them; otherwise `gh api` against the REST endpoint
(`gh pr create` is GraphQL-backed and fails where GraphQL is blocked):

```bash
gh api --method POST "repos/{owner}/{repo}/pulls" \
  -f head="<branch>" -f base="<default branch>" -f title="<title>" -F body=@<body file> \
  --jq .html_url
```

The printed URL is the `PR:` line in step 7.

Contents:

1. The change, the report under `maintenance/reports/<YYYY-MM-DD>-<job>.md`, or both: a
   change job writes each finding it may not fix in this PR into that report (step 6)
2. The run record, `maintenance/runs/<YYYY-MM-DD>-<job>.md`. Write it with the script, never
   edit MAINTENANCE.md for a run:
   `python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-runs.py" record --job <job> --output
   "<PR|report (n findings)>" --baseline "<status>" --ref <branch> [--report <file>]`

No commit to the default branch. The cooldown only starts when the PR is merged - on purpose;
the skip rule in step 1 catches the PR that is left lying around.

PR description: job, findings with evidence, what was changed and what deliberately was not,
baseline status before/after, diff lines.

**Blocked scan (scanner exit 6).** A required tool is missing or a data source is
unreachable, so at least one check ran on nothing. Deliver a report PR on the job branch,
for a change job too, with no code change. `maintenance/reports/<YYYY-MM-DD>-<job>.md` names
the job and, for each `[blocked]` line of the scanner, the check, the missing tool or
unreachable source, and the error class (`tool missing`, or `unreachable` with the HTTP
status or error type the scanner printed). Findings of the checks that did run go into the
same report. Write the run record as for any run, so the cooldown applies and the catalog
does not starve; its output is `report (blocked)`, except for a job that *Full history* in
`references/jobs.md` blocks: its output is `report (blocked: shallow clone)`,
so that the record does not move the job's window.

## Step 6 - One issue per actionable report finding

A report nobody acts on is noise. After the PR is open, file each report finding whose
proposal changes code, config or a gate as its own issue, and each finding left open as a
re-check issue. Findings that conclude "leave as is" or "no fix needed" get none.

- Title: the finding's heading. Body: where, evidence, proposal, and a link to the report in
  the PR (`maintenance/reports/<YYYY-MM-DD>-<job>.md`).
- Label `needs-triage` if the repo has it. If it does not, file with no triage label, do not
  create one, and say so in the finding's line of the PR description. Fixing the finding is
  not part of this run.
- A finding whose fix belongs in another repository is filed there, not in the maintained
  repo: same title, body and duplicate check, and the body links the PR and the report path
  in the source repo (`<owner>/<repo>#<PR>`, `maintenance/reports/<YYYY-MM-DD>-<job>.md`).
  If the session cannot write there, or the run's instructions forbid touching that
  repository, list the finding under *Not filed* with the target repository.
- A finding left open with a reason (deps-audit's `leave open`) becomes a re-check issue: the
  body names the condition that would change the decision and the date from which to
  re-check it. "Re-check on the next run" without an issue is not an outcome: no run reads
  earlier reports, so nothing would trigger the re-check.
- Duplicate check immediately before each create, not once at the start: search open issues
  for the finding's file and heading. A match gets no new issue; name it in the PR instead.
- A blocked scan (exit 6) files one issue per missing tool or unreachable source, not per
  check, change jobs included: title `Maintenance scan blocked: <tool or source>`, body the
  job, the checks it blocked and the error class. The duplicate check searches for the tool
  or host name, so the environment gap is fixed once instead of worked around every run.
  One exception: a `mutation-survivors` backend the bootstrap did not copy, because the
  repo lacks its language marker, gets no issue (mutation-survivors in `references/jobs.md`).
- If the search or the create fails, stop filing, keep the issues already created, and list
  the remaining findings under *Not filed* in the PR description. The run still counts.
- Then update the PR description: one line per finding with its issue number
  (`<owner>/<repo>#<n>` for one filed in another repository), the matching existing issue,
  or *Not filed*.

Change jobs file no issue for what their diff fixes. A finding a change job may not fix in
its PR, because the fix would change behavior, goes into
`maintenance/reports/<YYYY-MM-DD>-<job>.md` in the same PR and is filed like any report
finding. So is each finding of a change job that delivers a report instead of a change: an
abort from `references/jobs.md`, or a change discarded in step 4.

## Step 7 - Report completion

Exactly these five lines:

```
Job:       <name> (score <x.xx>, cooldown <n>d)
Skipped:   <jobs with an open PR or score < 1>
Result:    <n findings, m of them in the PR, k filed as issues>
PR:        <url or "no PR - report only">
Next job:  <name> (due from <date>)
```

`Next job` is the `next` line of `due` on the run's branch, which holds this run's record,
with the same `--skip` list.

## What this skill does not do

- Several jobs per run.
- Change the repo's own behavior to fix a finding.
- Report findings without evidence.
- Fix a report finding in the same run. It becomes an issue (step 6).
- Rebuild scanners that already run in the CI gate.
- Commit to the default branch.
