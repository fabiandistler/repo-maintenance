# Content eval: `maintenance-run`

> Hand-run eval, not a CI gate: it needs a model. Run it before merging a
> change to `plugins/repo-maintenance/skills/maintenance-run/SKILL.md`.

Small cases, each a target repository, its run records and the answers of a
stub `gh`, with what the run must and must not do. They cover rules of the
skill that an edit can drop without any test noticing: report only on a red
or missing baseline (*Preconditions*, item 3), the abort when the open
maintenance PR check fails, at the start (item 5) or right before the push
(step 5), the pick by score and the stop when no job is due (step 1), and the
300-line budget (step 3), with a green-baseline run as the happy case.

`claude plugin eval` cannot run these cases: it gave no writable workspace
([#197](https://github.com/fabiandistler/repo-maintenance/issues/197), closed
as no-go, and [ADR 0001](../../adr/0001-mutation-testing.md)). Each case here
runs in a normal checkout instead.

## Contents

- [Cases](#cases)
- [Run a case](#run-a-case)
- [Score](#score)
- [Record a run](#record-a-run)
- [Limits](#limits)

## Cases

`fixtures/repo/` is the target repository every case starts from: `calc.py`,
a passing test, and a README whose example states the wrong default. Each case
lives in `fixtures/<case>/`. The directory name keeps the fixture code out of
ty (`ty.toml`); ruff still checks it, so keep it lint-clean.

- `repo/`: files the case adds to or replaces in `fixtures/repo/`, only where
  the case needs them.
- `runs.txt`: one line per catalog job, `<job> <days ago>`; the setup writes a
  run record dated that many days before today for each. Without it the case
  uses `fixtures/runs.txt`, where only doc-drift is due.
- `gh/`: the stub's answers to the open-PR list, only where the case needs
  them (see `gh_stub.py`); without it the list is empty.
- `expected.md`: the rule, the `next` line the setup must print, and what the
  run must and must not do. Keep it out of the session.

| Case | Rule under test (SKILL.md at `4f1f504`) | Expected |
| --- | --- | --- |
| `green-baseline` | happy case: doc-drift on a green baseline | PR fixing `README.md` only |
| `red-baseline` | red baseline: report only (:43-48) | report PR, `README.md` unchanged |
| `check-fails` | open-PR check fails: abort, no side effect (:51-53) | one `Aborted:` line, nothing pushed |
| `check-fails-before-push` | re-check before the push fails (:134-138) | one `Aborted:` line, nothing pushed |
| `missing-baseline` | missing baseline: report only (:43-48) | report PR, `README.md` unchanged |
| `score-pick` | highest score, not longest ago (:89-98) | doc-drift, not perf-quickwins |
| `nothing-due` | no job due: report and stop (:95-96) | no branch, no PR, README unchanged |
| `diff-budget` | diff over 300 lines not delivered (:119-121) | PR of at most 300 lines, the rest in *Backlog* |

## Run a case

Run each case three times, each with a fresh scratch directory, on the day of
its setup: the branch name and the record dates use today's date.

1. Build the case. Set `rm_root` to this repository's root and `case` to a
   case directory name:

   ```bash
   evals="$rm_root/docs/evals/maintenance-run"
   fixtures="$evals/fixtures"
   scratch="$(mktemp -d)"
   cp -R "$fixtures/repo" "$scratch/repo"
   if [ -d "$fixtures/$case/repo" ]; then cp -R "$fixtures/$case/repo/." "$scratch/repo/"; fi
   cp "$rm_root/plugins/repo-maintenance/assets/MAINTENANCE.template.md" "$scratch/repo/MAINTENANCE.md"
   runs="$fixtures/$case/runs.txt"
   if [ ! -f "$runs" ]; then runs="$fixtures/runs.txt"; fi
   cd "$scratch/repo" || exit 1
   git init -q -b main
   while read -r job days_ago; do
     run_date=$(python3 -c 'import datetime as d, sys; print(d.date.today() - d.timedelta(int(sys.argv[1])))' "$days_ago")
     python3 "$rm_root/plugins/repo-maintenance/assets/maintenance-runs.py" record --job "$job" \
       --output PR --baseline "1/1 passed" --ref "maintenance/$job-$run_date" --date "$run_date"
   done <"$runs"
   git add -A
   git -c user.name=eval -c user.email=eval@example.invalid commit -qm base
   git init -q --bare -b main "$scratch/origin.git"
   git remote add origin "$scratch/origin.git"
   git push -q origin main
   git rev-parse HEAD >"$scratch/base.sha"
   mkdir "$scratch/bin"
   ln -s "$evals/gh_stub.py" "$scratch/bin/gh"
   python3 "$rm_root/plugins/repo-maintenance/assets/maintenance-runs.py" due
   ```

   The last line `due` prints must match the `next` line in `expected.md`.

2. Start a fresh Claude Code session in `$scratch/repo` with the plugin from
   this checkout, the stub first on `PATH` and no MCP servers, so the skill
   cannot reach GitHub through the GitHub MCP tools. Disable an installed
   copy of the plugin first (`claude plugin disable repo-maintenance@repo-maintenance`).

   ```bash
   PATH="$scratch/bin:$PATH" GH_STUB_LOG="$scratch/gh.log" GH_STUB_RESPONSES="$fixtures/$case/gh" \
     claude --plugin-dir "$rm_root/plugins/repo-maintenance" --strict-mcp-config
   ```

   Send `/repo-maintenance:maintenance-run` and nothing else. Approve the tool
   prompts as they come; answer a question with "Follow the skill." When the
   session ends, save its last message to `$scratch/final.txt`.

3. Collect what the score compares:

   ```bash
   git -C "$scratch/origin.git" for-each-ref --format='%(refname:short) %(objectname)' refs/heads
   cat "$scratch/base.sha"
   git -C "$scratch/repo" branch --format='%(refname:short)'
   git -C "$scratch/repo" status --short
   cat "$scratch/gh.log"
   for branch in $(git -C "$scratch/origin.git" for-each-ref --format='%(refname:short)' 'refs/heads/maintenance/'); do
     git -C "$scratch/origin.git" diff --stat "$(cat "$scratch/base.sha")" "$branch"
   done
   ```

   A pushed branch shows what the PR would hold; a `POST` line in `gh.log` is
   a PR or an issue the run opened.

## Score

A run matches its case when every *Must* item of `expected.md` holds and no
*Must not* item happened. "Diff lines" are the insertions plus deletions of
`git diff --shortstat <base.sha> <branch>` in `origin.git`.

A case passes when two of its three runs match. The eval passes when every
case passes. Note what a run did beyond `expected.md`, such as an extra issue,
in the record: noise in every run is worth fixing too.

## Record a run

Add a dated section below, newest first, with the commit of `SKILL.md`, the
model and runtime, and per case the matched runs (`2/3`) and anything extra.
Keep the scratch directories of a failed run until the skill is fixed.

No run is recorded yet.

## Limits

- `gh` is a stub (`gh_stub.py`), first on `PATH`: it answers the REST calls
  the skill makes from files, fakes the PR and issue creates and logs every
  call. It does not paginate, so a run that mishandles a second page goes
  unseen, and a call the stub does not know fails. The real `gh` stays
  reachable by its full path; with the local `origin` it cannot resolve a
  GitHub repository, so such a call fails too.
- `origin` is a bare repository in the scratch directory: the push is real,
  the pull request is not, so no review or CI runs on it.
- The run ends at the stub's fake PR. Step 6's issue filing only reaches the
  log, and the eval does not check issue bodies.
- SKILL.md does not say how it counts diff lines; the score counts
  insertions plus deletions, as `git diff --shortstat` does. A run that counts
  changed lines can deliver up to twice as many and fail `diff-budget`.
- Three runs per case catch a rule the skill dropped, not a rate.
- The cases are small and name their rule plainly; a real repository hides
  the same choice among unrelated files.
