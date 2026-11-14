---
name: maintenance-run
description: >-
  Runs exactly ONE due maintenance job from the MAINTENANCE.md catalog in a repo and delivers
  the result as a report or a small PR on a maintenance branch. Picks the job by relative
  overdueness, keeps the diff under 300 lines, and never changes the repo's own behavior. Sets up
  MAINTENANCE.md, the scanner, and the CI gate if the repo does not have them yet.
  Use this skill for "maintenance", "maintenance run", "run the next maintenance job",
  "next due maintenance job", "MAINTENANCE.md", "repo hygiene" - and when a scheduled task
  triggers a maintenance run for a repo. Do not use for ad-hoc reviews of a branch or PR.
  Setting up git hooks on their own is prek-hooks.
---

# maintenance-run

One run = one job = one PR. Anything else is a bug in this skill.

## Scope: what belongs in the catalog at all

A job belongs here only if a question is still open after the tools have run.
If a linter or scanner finds the problem completely, it belongs in the CI gate, not in an
agent run - a job that finds nothing when CI is green only burns rotation slots. Retire such
a job in the repo's `MAINTENANCE.md` with the cooldown `off`; deleting its row makes
`asset-drift` append it again.

| Layer | Who | Examples |
|---|---|---|
| CI gate (blocks) | Tool | gitleaks, ruff (default rules), bandit, lintr (via the repo's .lintr), zizmor, invisible characters in instruction files, uv audit, Python EOL |
| CI report (flags) | Tool | `maintenance-new-deps`: new dependencies not in or brand-new on PyPI/CRAN |
| Scanner (finds) | `maintenance-scan.sh`, `maintenance-assets.py check` | renv::vulns, OSV CRAN advisories vs. DESCRIPTION, pip-audit (no uv.lock), `__all__` and grep candidates, copies that drifted from the installed plugin |
| Catalog (judges) | this skill | Breaking-change risk, export really dead, doc drift, error edges |

If someone asks to add a job that a tool answers conclusively: decline and propose the
CI rule instead.

## Preconditions - on violation, abort and report

1. Git repo, clean working tree, on the up-to-date default branch. Run
   `"${CLAUDE_PLUGIN_ROOT}/skills/maintenance-run/references/sync-default-branch.sh"`
   without asking: on a clean tree it leaves any other branch (often one an earlier run left
   checked out) for the default branch, fast-forwards it and prints one line saying so; show
   that line. A non-zero exit (4: dirty tree) is a violation; its message is the reason.
2. Baseline recorded: `R CMD check` or `pytest` BEFORE the run. Note the status.
   Red or missing baseline -> report jobs only, with no code or documentation corrections.
   Record doc-drift findings in a report; report artifacts and catalog updates still follow
   step 5. Evaluated after precondition 3: the bootstrap is allowed on a red or missing
   baseline because it changes no package code, and the baseline status goes into the
   bootstrap PR description.
3. `MAINTENANCE.md` exists. Checked BEFORE precondition 2. If not: bootstrap (see below)
   and STOP THERE.
4. The catalog has no per-run fields left (no `Last run` column, no run history, no status
   block). If it has: this run is the migration to run records (below), one PR, then STOP.
5. The open maintenance PR check (below) succeeds. If it fails, abort with no side effect:
   no branch pushed, no PR, no file changed. Report one line instead of the step 6 block:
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

## Bootstrap (only if MAINTENANCE.md is missing)

Branch `maintenance/init-<YYYY-MM-DD>`, one PR, then stop. Catalog setup is not a maintenance run.
Open it with the PR command from step 5.

Copy the catalog, the scanner with its helper scripts, and the CI gates the repo is missing.
The asset list, with each asset's target path and the repo facts it applies to (CI system,
`DESCRIPTION`, `pyproject.toml`, `requirements.txt`, `uv.lock`, `.python-version`), lives in
one place: the plugin's `maintenance-assets.py` (with its `maintenance_assets` package). Pass the repo's CI system, `github` (GitHub
Actions), `azure` (Azure Pipelines) or `none`, and check the dry run first:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" copy --ci github --dry-run
python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" copy --ci github
```

Where the plugin cannot tell its own commit (a synced plugin has no `.git`), it exits 2 and
says how to pass `--plugin-sha`.

It never overwrites an existing file: a gate the repo already has is printed as `kept`. It
records each copy in `maintenance/assets.lock` (path, source, plugin commit, SHA-256; for
the CI workflows pin-normalized, since the repo's Dependabot owns the action pins), which
the `asset-drift` job compares against later plugin versions; commit the lock with the copies.
Git hooks and the Dependabot config are not in that list; their own scripts write them:

- Git hooks -> skip if the repo already has `.pre-commit-config.yaml` or `prek.toml`, or if
  the user sets up hooks via the standalone prek-hooks skill in a separate PR (bootstrap and
  standalone run would otherwise fight over one hook config). List the skip reason in the PR
  body. Otherwise run
  `"${CLAUDE_PLUGIN_ROOT}/skills/prek-hooks/references/setup-hooks.sh" --no-install`
  (the prek-hooks skill). It writes `.pre-commit-config.yaml` from fragments, gitleaks and the
  5000-token file limit included, and stages the limit's script `scripts/hooks/check-file-tokens.sh`;
  in a shell repo it also stages the Bats submodules under `test/bats/` for the pre-push hook,
  plus `test/smoke.bats` when the repo has no `test/*.bats` yet.
  `--no-install` keeps the new hooks out of the bootstrap commit; installing them is the repo
  owner's call. Never pass `--force`. Also never pass `--builtin` or `--compat`: the script
  auto-selects the builtin base for pure R repos and compat otherwise (decision recorded in
  #47, lands separately). Branch on the exit code from its `--help`: an existing
  hook config counts as an existing gate; a missing `prek` or no detected language means no
  hook config, listed as such in the PR. Do not run `prek run --all-files`: reformatting the
  repo is not part of the bootstrap PR.
- Dependabot (GitHub only) -> skip if the repo is configured for Renovate (`renovate.json` or
  another Renovate config file), and list the skip reason in the PR body. Otherwise run
  `"${CLAUDE_PLUGIN_ROOT}/skills/maintenance-run/references/setup-dependabot.sh"`. The gate's
  actions are SHA-pinned, and Dependabot is what moves those pins. The script writes
  `.github/dependabot.yml` for the actions and the package ecosystems it finds at the repo root,
  or appends the missing entries to an existing config. Branch on the exit code from its
  `--help`: on exit 4 it wrote nothing and printed the entries; put them in the PR description
  for the owner to add.

List in the PR description which gates already existed and were therefore left untouched.

The GitHub gate runs zizmor over the whole repo, and its `unpinned-uses` audit fails every
action ref that is a tag or a branch. Pin the actions of the repo's existing workflows to commit
SHAs, with the zizmor version the gate pins. The fix looks up each tag through the GitHub API, so
it needs the token; without one it pins nothing, and the tag refs go into the PR description as
not pinned. `--exclude-newer-package zizmor=false` exempts that pin from a uv cooldown
(`exclude-newer`) in the user's `uv.toml`, which would otherwise hide a zizmor release younger
than the cooldown; keep it on every zizmor call below and do not swap the version by hand.

```bash
v="$(sed -n 's/^[[:space:]]*version:[[:space:]]*\([0-9][0-9.]*\).*/\1/p' .github/workflows/maintenance-gate.yml)"
GH_TOKEN="$(gh auth token)" uvx --exclude-newer-package zizmor=false "zizmor@${v:?}" \
  --no-online-audits --min-severity=high --fix=unsafe-only .github/workflows/
git diff -U0 -- .github/workflows/ | grep -E '^[-+][^-+]' | grep -vE '^[-+][[:space:]]*(-[[:space:]]+)?uses:'
```

Each pin becomes `<action>@<commit SHA> # <tag>`, and Dependabot moves it from then on. The
last command must print nothing. If it prints a line, the fix changed more than `uses:` refs:
undo it with `git checkout -- .github/workflows/` and list the tag refs in the PR description
instead.

Only after that check, fix zizmor's `artipacked` finding (the check above reverts every
workflow change that is not a `uses:` line, so running this first would cost the pins):

```bash
"${CLAUDE_PLUGIN_ROOT}/skills/maintenance-run/references/fix-artipacked.sh"
```

It sets `persist-credentials: false` on each `actions/checkout` step, so the token checkout
leaves in `.git/config` cannot leak through an uploaded artifact. A job whose later steps use
those credentials (`git push` and other remote git commands, a commit or push action,
`pkgdown::deploy_to_branch`) keeps its checkout as it is; copy the script's `Kept:` lines into
the PR description for the owner. The r-lib pkgdown template's deploy action pushes with its
own token, so its checkout is fixed. Exit 5 means there was nothing to change.

Then run zizmor as the gate does and list its findings in the PR description. Its online audits
need the token too:

```bash
GH_TOKEN="$(gh auth token)" uvx --exclude-newer-package zizmor=false "zizmor@${v}" --persona=regular --min-severity=medium .
```

Without a token, zizmor runs offline and says so in a WARN line ("running in offline mode");
behind the session proxy, the online audits fail with HTTP 401 and zizmor aborts with no
findings. In either case, run with `--offline` and note in the PR description that online
audits were skipped locally; the CI gate runs them with the workflow token.

```bash
uvx --exclude-newer-package zizmor=false "zizmor@${v}" --offline --persona=regular --min-severity=medium .
```

An `unpinned-uses` finding that is left names a ref the fix could not resolve, such as a tag
that does not exist: list it as not pinned, with that reason, and leave the ref as it is. An
`artipacked` finding that is left is a checkout the script kept: list it with its reason. The
fixes for the other findings (`excessive-permissions`, `template-injection`, ...) change what
the workflow does; they are for the repo owner, not for the bootstrap PR.

The same applies to ruff: the gate runs `ruff check .` with ruff's default rule set (no
`--select`, so the repo's own `[tool.ruff]` config and ignores apply). Run `uvx ruff check .`
and `uvx bandit -r . -q` before opening the PR and list the findings in the PR description.
Fixing them is not part of the bootstrap PR.

The r-lint gate runs bare `lintr::lint_package()` and reads the repo's committed `.lintr`
as the lint scope; the setup script (above) wrote the default - object_usage +
unused_import, brace_linter off - only when the repo had none. Run the same command before
opening the PR and list pre-existing findings in the PR description:

```bash
Rscript -e 'l <- lintr::lint_package(); print(l); if (length(l)) quit(status = 1)'
```

Scope a finding out in `.lintr` only when it is a false positive: an `exclusions: list()`
entry (per file name as a list element, reason named as an R comment inside the list), never
a code fix in the bootstrap PR. When the local machine has no R or no lintr, say so in the
PR description instead of skipping the check silently - the gate runs with a fresh R and
`extra-packages: any::lintr, local::.`.

One guard against the bootstrap itself in an R package: `R CMD build` now ships the
top-level files the bootstrap created (`MAINTENANCE.md`, `scripts/`, `maintenance/`), and
the NOTE `R CMD check` then reports makes step 4's post-run check differ from the recorded
baseline. Add the usethis-style anchored lines `^MAINTENANCE\.md$`, `^scripts$`,
`^maintenance$` - and `^\.lintr$` when a `.lintr` now exists in the repo - to
`.Rbuildignore`, each only when that exact line is not already there.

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

Job details, evidence rules, and abort criteria are in `references/jobs.md`. Read that file
before running the job.

If the job has a scanner, run it first and do NOT search yourself; on exit 6 (a check was
blocked) deliver as under *Blocked scan* in step 5:

```bash
scripts/maintenance-scan.sh <job>
```

`asset-drift` is the exception: its scanner compares the repo's copies with the installed
plugin, so it runs from the plugin:
`python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" check --ci <github|azure|none>`.

## Step 3 - Diff budget

A diff over 300 lines is not delivered. Implement the most valuable subset and put the rest
under *Backlog* in MAINTENANCE.md. A large maintenance PR does not get read, so it does not
get merged.

The budget applies to maintenance jobs. The bootstrap PR is exempt for vendored files copied
unchanged from `assets/` or by setup-hooks.sh (`scripts/hooks/check-file-tokens.sh`), and
for `maintenance/assets.lock`; repo-specific edits inside the PR still count.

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

The printed URL is the `PR:` line in step 6.

Contents:

1. The change, the report under `maintenance/reports/<YYYY-MM-DD>-<job>.md`, or both: a
   change job writes each finding it may not fix in this PR into that report (step 5b)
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
does not starve; its output is `report (blocked)`.

## Step 5b - One issue per actionable report finding

A report nobody acts on is noise. After the PR is open, file each report finding whose
proposal changes code, config or a gate as its own issue. Findings that conclude "leave as
is" or "no fix needed" get none.

- Title: the finding's heading. Body: where, evidence, proposal, and a link to the report in
  the PR (`maintenance/reports/<YYYY-MM-DD>-<job>.md`).
- Label `needs-triage` if the repo has it. Fixing the finding is not part of this run.
- Duplicate check immediately before each create, not once at the start: search open issues
  for the finding's file and heading. A match gets no new issue; name it in the PR instead.
- A blocked scan (exit 6) files one issue per missing tool or unreachable source, not per
  check, change jobs included: title `Maintenance scan blocked: <tool or source>`, body the
  job, the checks it blocked and the error class. The duplicate check searches for the tool
  or host name, so the environment gap is fixed once instead of worked around every run.
- If the search or the create fails, stop filing, keep the issues already created, and list
  the remaining findings under *Not filed* in the PR description. The run still counts.
- Then update the PR description: one line per finding with its issue number, the matching
  existing issue, or *Not filed*.

Change jobs file no issue for what their diff fixes. A finding a change job may not fix in
its PR, because the fix would change behavior, goes into
`maintenance/reports/<YYYY-MM-DD>-<job>.md` in the same PR and is filed like any report
finding. So is each finding of a change job that delivers a report instead of a change: an
abort from `references/jobs.md`, or a change discarded in step 4.

## Step 6 - Report completion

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
- Fix a report finding in the same run. It becomes an issue (step 5b).
- Rebuild scanners that already run in the CI gate.
- Commit to the default branch.
