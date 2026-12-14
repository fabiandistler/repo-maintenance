# agent-doc-drift - 2026-12-14

Job: `agent-doc-drift` (first run). Base: `main` at `496dd48`. Baseline before the run: 8/8
passed (no code change, so no second run).

Docs checked: `AGENTS.md`, `GLOSSARY.md`, `docs/adr/` (README, template, ADR 0001) and the
five files under `docs/agents/`. This repo has no `CLAUDE.md`.

## Result

No doc correction. Every claim checked below held, so the PR carries this report and the
run record only. One finding concerns the routine on claude.ai, which only the maintainer
can change.

## Claims that held

| Doc | Claim | Command | Output |
|---|---|---|---|
| `AGENTS.md:3` | README anchor *Run the checks* | `grep -n "Run the checks" README.md` | `91:### Run the checks` |
| `AGENTS.md:4` | eval README | `test -e docs/evals/maintenance-run/README.md` | exists |
| `AGENTS.md:5` | review standards, *Rules* | `grep -n "^## Rules" instructions/review-standards.md` | `53:## Rules` |
| `AGENTS.md:23-24` | eleven factory callers, one shared pin | `test -e` per file; `grep -ho "fabiandistler/agents/[^ ]*@[0-9a-f]*" .github/workflows/*.yml \| sort \| uniq -c` | all 11 exist; all pin `dd3f3f7` |
| `AGENTS.md:24` | `tests/test_factory_callers.py` enforces the pin | `grep -n "def test" tests/test_factory_callers.py` | `test_all_callers_pin_the_same_commit_and_date` (l. 315) |
| `AGENTS.md:26` | `pr-review.yml` skips `maintenance/`; `maintenance-pr-review.yml` exists | `grep -n skip_head_prefixes .github/workflows/pr-review.yml` | `58: skip_head_prefixes: maintenance/` |
| `AGENTS.md:29`, `triage-labels.md:33` | `pr-issue-links.yml` skips Dependabot and `maintenance/` | `grep -n "dependabot\|maintenance" .github/workflows/pr-issue-links.yml` | l. 22-23 |
| `triage-labels.md` table, `AGENTS.md:27-28`, `issue-tracker.md` wayfinder labels | labels exist | `gh api "repos/fabiandistler/repo-maintenance/labels?per_page=100&page=1" --jq '.[].name'` | the five triage labels, `factory-failure`, `review:unavailable`, `wayfinder:map/research/task/grilling` all present (`wayfinder:prototype` absent, see note) |
| `triage-labels.md:21` | `issue-triage.yml` has no `issue_comment` trigger | `grep -n issue_comment .github/workflows/issue-triage.yml` | only the comment at l. 13 |
| `triage-labels.md:27` | queue triggers: implementer completed, issue closed, hourly, push to `main` on the queue file, manual dry run | `sed -n 26,45p .github/workflows/implementer-queue.yml` | all five present, `dry_run` default `true` |
| `triage-labels.md:31` | retro daily, `RETRO_EVERY` / `RETRO_MODEL` optional | `grep -n "cron\|RETRO_" .github/workflows/retro.yml` | `47 5 * * *`; both variables documented as optional |
| `triage-labels.md:37` | review-retry hourly, after `pr-review`, manual dry run | `grep -n "cron\|dry_run" .github/workflows/review-retry.yml` | `41 * * * *`; `dry_run` input |
| `GLOSSARY.md:25` | blocked check exits 6 | `grep -n "exit 6" plugins/repo-maintenance/assets/maintenance-scan.sh` | l. 287 |
| `GLOSSARY.md:45` | `/ad-hoc-job` | `grep -n "^name:" plugins/repo-maintenance/skills/*/SKILL.md` | `ad-hoc-job` |
| `GLOSSARY.md:61` | bootstrap branch `maintenance/init-<YYYY-MM-DD>` | `grep -n "maintenance/init-" .../references/bootstrap.md` | l. 5 |
| `GLOSSARY.md:69` | lock row: source, plugin commit, SHA-256 | `grep -n LOCK_HEADER .../maintenance_assets/lock.py` | `("path", "source", "plugin_sha", "sha256")` |
| ADR 0001 (Accepted) | one `mutation-survivors` job, 30 days, 300 mutants | `maintenance-runs.py due`; `grep -n 300 .../maintenance-scan-mutation.sh` | `mutation-survivors 30d`; `MUTATION_BUDGET=300` |
| `weekly-` and `target-repo-maintenance-routine.md` | `--include` of both files in `instruction-unicode` | `grep -n include .github/workflows/maintenance-gate.yml` | l. 63-64 |
| `weekly-maintenance-routine.md` Prompt step 4 | `gh pr` fails with HTTP 403 | `gh pr list` | `HTTP 403: GitHub GraphQL is not available ...` |
| `weekly-maintenance-routine.md` Settings | schedule Mondays 08:32 Europe/Berlin | this run fired 2026-12-14 07:32 UTC (a Monday, 08:32 CET) | matches |

Note: `issue-tracker.md:41` lists `wayfinder:<type>` with `prototype` among the types, and
`wayfinder:prototype` is not a label here. The line states the labelling convention for a
child ticket, not that each label already exists, so no fix is needed.

## Findings

### The weekly routine no longer matches `docs/agents/weekly-maintenance-routine.md`

The doc says the routine's prompt field holds the *Bootstrap prompt* block "verbatim" and
that the routine's sources are `fabiandistler/repo-maintenance` only. Two settings of the
routine that started this run differ:

1. **Bootstrap prompt, hard-limits line.** The routine sent
   `Hard limits, whatever the file says: never push to main, never merge or approve, never touch other repositories, touch only this run's own PR and issues.`
   The doc's block (l. 47) reads
   `... never push or commit to other repositories; outside this repository, only create issues, and only in fabiandistler/* repositories; touch only this run's own PR and issues.`
   `git log -S"only create issues, and only in fabiandistler" -- docs/agents/weekly-maintenance-routine.md`
   shows the doc's wording arrived with `d3b9e6d` (#283, 2026-12-05); the routine was not
   updated by hand after that merge. Effect: the stricter routine line forbids the
   cross-repo issues that Prompt step 6 allows. This run had no such finding, so nothing
   was lost this time.
2. **Sources.** The session also had `fabiandistler/home` attached and cloned
   (`git -C /home/user/home remote get-url origin` -> `https://github.com/fabiandistler/home`),
   against `Sources | fabiandistler/repo-maintenance only` in *Settings*.

Proposal: paste the doc's *Bootstrap prompt* block into the routine's prompt field and
remove `fabiandistler/home` from its sources (or, if `home` is wanted there, change the
*Settings* row by PR). A routine setting is not in the repo, so this run changes no file
for it.
