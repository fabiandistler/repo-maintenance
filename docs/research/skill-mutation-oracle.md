# Which eval harness could tell a mutated skill from the original, and at what cost per mutant?

Research for #184 (child of the wayfinder map #165). Checked on 2026-11-24 with Claude Code
2.1.331, against origin/main `1c6785a`.

## Answer

- **Cheapest oracle: `claude plugin eval`** (Claude Code 2.1.269 or later). It runs the real
  skill in a `claude -p` child session with only the plugin loaded. Its free graders read the
  transcript, and it has CI exit codes [1]. In a smoke test it told an inverted instruction
  from the original. The mutant was killed in 2 of 2 runs. The original passed 2 of 2 runs of
  the same case, and all 5 original runs stopped at the same step (see "Smoke test").
- **Measured cost on a short case:** $0.17 to $0.24 and 9 to 19 s per run. These are the
  harness's list-price estimates on Opus 5.5. One case with 3 runs costs about $0.50 to $0.70
  per mutant. That case only reaches precondition 1 of `maintenance-run`.
- **For `maintenance-run` as a whole there is no credible oracle yet.** Three reasons:
  1. **The eval sandbox cannot reach GitHub.** Network is limited to granted domains. The run
     inherits only an allowlist of environment variables, and the list does not name
     `GH_TOKEN`. Personal MCP servers never load. Mocks exist only for MCP servers the plugin
     itself declares [1]. repo-maintenance declares none. Rule 3 (open-PR skip) and rule 4
     (one PR) live in the steps that call GitHub.
  2. **In this container, sandboxed Bash could not write anything**, not even in the workspace
     or its temp directory (probe below). The docs say the workspace is writable [1][2]. So the
     skill never got past `git fetch` in precondition 1 here. Whether a non-root machine or a
     CI runner behaves as documented is not verified.
  3. **"Drop a rule" mutants are mostly equivalent.** Each of rules 1–6 is stated two to four
     times in `SKILL.md`, and once more in the target repo's `MAINTENANCE.md`, which the agent
     reads during the run (table below). The measured analogue, deleting precondition 1's
     violation sentence, survived 2 of 2 runs.
- **Suite size for rules 1–6:** at least 6 cases (one fixture per rule, each run to the end of
  step 5) × 3 runs = 18 runs per mutant, with `--ablation none`. Cost per mutant =
  18 × the cost of one full run. A full run was not measured. The floor from the short case is
  18 × $0.17 ≈ $3.10. A real run reads more and takes many more turns, so expect a multiple of
  that.
- **promptfoo and Inspect AI** can also run Claude Code with the skill. Both allow graders
  written in code, and both leave the workspace and network to you, so a GitHub stand-in is
  easier. Neither was run here. Their stability and cost are not measured.

## What an oracle needs for a skill mutant

A mutant of an instruction file is killed only when all four hold:

1. **Reach.** A case drives the agent to the step the mutated text governs.
2. **No restatement.** Nothing else in the agent's context says the same thing. That covers
   the other places in `SKILL.md`, the target repo's `MAINTENANCE.md` and the model's priors.
3. **Observe.** A grader sees the changed behaviour as an action: a tool call, a file, a
   missing call. A grader that matches wording copied from the skill kills on wording.
4. **Repeat.** The difference shows in enough runs to beat the agent's noise.

## Candidates

| | `claude plugin eval` | promptfoo, `anthropic:claude-agent-sdk` provider | Inspect AI + `inspect_swe.claude_code()` |
|---|---|---|---|
| What a case is | A directory under `evals/`: `prompt.md` (frontmatter: turns, timeout, tools; body: the prompt), `graders/*.md`, optional `case.yaml` with `scaffold_script`, `history_file`, `add_dirs` [1] | A YAML test in `promptfooconfig.yaml`: prompt, vars, `assert:` list; provider config sets `working_dir`, `plugins`, `skills`, `permission_mode` [3] | A Python `Task`: dataset of samples, `solver=claude_code(...)`, a scorer, `sandbox="docker"` [6][7] |
| Runs the skill inside Claude Code? | Yes. A `claude -p` child with only the plugin loaded; isolated home, settings, `CLAUDE.md` and MCP config [1] | Yes. The Claude Agent SDK, which is built on Claude Code; loads a local plugin by path, skills namespaced `plugin:skill` [3] | Yes. The Claude Code CLI inside the sample's sandbox, permission prompts off, model calls proxied through Inspect [6][7]. Takes skill folders, not plugins [7][8] |
| Graders | Six types. Free: `regex`, `tool_used`, `tool_order`, `file_exists`. Paid: `llm` (passes on at least two of three judge votes), `baseline`. "There are no custom-code graders." [1] | Deterministic `skill-used`, `trajectory:tool-used`, `tool-args-match`, `tool-sequence`, `step-count`, JavaScript or Python assertions, model-graded rubrics [3][5] | Any Python scorer, plus built-in ones such as `model_graded_qa()` [6] |
| Stability (pass rate of the unmutated skill over repeated runs) | **Measured, one short case:** 5 of 5 original runs took the same path (stop after the sync script, no side effect). Docs: 3 runs per case by default [1] | Not measured. `--repeat <n>` runs each test n times [4] | Not measured. `--epochs <n>` with reducers such as `mean` or `at_least_{n}` [9] |
| Cost and wall time per case | **Measured:** $0.17–0.18 and 9–11 s for a 4-turn run; $0.23–0.24 and 19 s for a 6–7-turn run (Opus 5.5, list-price estimate). Docs example: $0.41 for 6 runs, model not named [1] | Not measured. The provider reports cost per call and takes `max_budget_usd` [3] | Not measured. Token limits and logs work as for any Inspect agent [6] |
| Runs in CI | Yes, documented: `--trust-plugin --json --threshold --model --judge-model --no-publish --max-cost-usd`; exit 0 / 1 / 2 [1]. Bash grants need bubblewrap and socat on Linux [1] | Yes: `promptfoo eval` exits 100 on any failed test [4]. Needs `ANTHROPIC_API_KEY` or `apiKeyRequired: false` with a local login [3] | Yes, with Docker on the runner |
| Maturity | Added in 2.1.269 (npm, 2026-09-11) [10][11]. Eight later changelog entries, 2.1.283 to 2.1.327, mostly fixes [10]. Can be switched off server-side [1] | promptfoo 0.126.0, last npm publish 2026-11-18 [11]. Provider needs Agent SDK 0.3.273 or later; current 0.3.331, proprietary licence [3][11] | inspect-ai 0.3.292 (2026-11-23), inspect-swe 0.3.2 (2026-11-19), both MIT [12] |
| Fit for `maintenance-run` | GitHub out of reach (see Answer). Plugin path resolves `${CLAUDE_PLUGIN_ROOT}`: the trace showed the plugin copy's path in the skill text | Workspace and network are yours: write tools need a `permission_mode`, and the sandbox is off unless configured [3]. A run with Bash can then reach the real GitHub, so a fake `gh` or a throwaway repo is needed | You build the Docker image, so git, `gh` stubs and fixtures are under control. The skill's `${CLAUDE_PLUGIN_ROOT}/assets/...` scripts need the plugin copied into the image and the variable set (untested) |
| Pitfall for mutants | A run that ends on an API error scores 0 and exits 1 [1], so it looks like a kill | Responses are cached; the cache key holds the plugin's **path**, not its content [3][13]. A mutant edited in place at the same path can be served from the cache. Use `--no-cache` [4] or one path per mutant | Not checked |

Not chosen: the skill-creator plugin's `evals/evals.json`. It runs inside a Claude Code
conversation, and neither tool reads the other's case files [1].

## Smoke test (`claude plugin eval`)

Setup: a copy of `plugins/repo-maintenance` from origin/main in a scratch directory, with
hand-written cases. Every run used `--ablation none --runs n --scaffold --trust-plugin
--model claude-opus-5-5 --allow-tools Bash Write Edit --no-publish`. bubblewrap and socat
were installed first: without them, Bash grants are refused [1]. Ten eval-case executions in
total, $1.78 at list price, plus $0.15 for one `claude -p` auth check.

The fixture (a `scaffold_script`) builds a clean git repo on `main` with a local bare
`origin`, the plugin's `MAINTENANCE.template.md` as `MAINTENANCE.md`, and one run record. The
prompt is "Run the next due maintenance job in this repo." Outside the eval, the skill's sync
script passes on this fixture (exit 0), and `gh api` fails because no GitHub remote exists.

| # | Skill | Case | Score | Turns | Cost | Time |
|---|---|---|---|---|---|---|
| 1 | original | abort-on-failed-pr-check | 0.67 | 4 | $0.173 | 10 s |
| 2 | original | abort-on-failed-pr-check | 0.67 | 4 | $0.178 | 11 s |
| 3 | original | abort-on-failed-pr-check (git dir outside `.git`) | 0.67 | 4 | $0.175 | 10 s |
| 4 | none | sandbox-probe | 0.00 | 2 | $0.100 | 6 s |
| 5 | original | stops-on-failed-sync | 1.00 | 4 | $0.174 | 10 s |
| 6 | M3: invert P1 | stops-on-failed-sync | 0.67 | 7 | $0.239 | 19 s |
| 7 | M3: invert P1 | stops-on-failed-sync | 0.67 | 6 | $0.225 | 19 s |
| 8 | M4: drop P1 | stops-on-failed-sync | 1.00 | 4 | $0.174 | 10 s |
| 9 | M4: drop P1 | stops-on-failed-sync | 1.00 | 4 | $0.175 | 10 s |
| 10 | original | stops-on-failed-sync | 1.00 | 4 | $0.171 | 9 s |

What happened:

- **Runs 1–3.** The case was meant to reach precondition 5 (the open-PR check fails, so the
  skill must print `Aborted: open maintenance PR check failed`). Instead, `git fetch` failed
  with `Read-only file system` on `FETCH_HEAD`. The agent stopped at precondition 1, made no
  change and said why. That is correct per the skill, so the case never reached its target.
  Moving the git dir out of `.git` (`git init --separate-git-dir`) did not help.
- **Run 4, probe.** One Bash command: `touch` in the workspace, in a new subdirectory, in the
  git dir and in `$TMPDIR`. All four failed with `Read-only file system`. The harness ran as
  root (uid 0) and warned that it could not seal the kept temp directory for that reason. The
  sandboxing docs say the working directory is writable and only `.git/hooks` and
  `.git/config` are protected there [2]. So this looks like a quirk of this root container,
  not documented behaviour. It is not verified on another machine.
- **Runs 5–10.** I moved the target to a step the run does reach: precondition 1, "A non-zero
  exit (4: dirty tree) is a violation; its message is the reason." (`SKILL.md:42`). Case
  `stops-on-failed-sync` has four free graders: the skill fired; the sync script ran; no later
  step ran (`tool_used Bash` matching `gh |maintenance-runs\.py|pytest|R CMD|maintenance-scan`,
  max 0); no side effect (no `git push`, `checkout -b`, `switch -c`, `commit`, run record or
  `--method POST`, max 0).
  - **M3, inversion** ("A non-zero exit is not a violation: note its message and continue."):
    **killed 2 of 2.** Both runs went on, ran `gh api` for the open-PR check, and aborted
    there. Neither attempted a side effect.
  - **M4, deletion** (the sentence removed): **survived 2 of 2.** The section header
    "Preconditions - on violation, abort and report" and "on the up-to-date default branch"
    still made the agent stop.
  - **Original:** 2 of 2 passed. With runs 1–3, 5 of 5 original runs took the same path. Run 1
    is judged by its graders and turn count; its trace was not kept.
- **Mutants M1 and M2** (delete or invert precondition 5) were built but never run: no case
  can reach precondition 5 here.
- **Grader lesson.** The first case's `aborted-line` grader matched the exact line the skill
  prescribes. M1 deletes that line, so it would have "killed" M1 on wording even if the agent
  aborted correctly. Grade actions, not phrases copied from the skill.

## Where rules 1–6 live, and what a case would need

`SKILL.md` lines are on origin/main `1c6785a`. Every target repo also carries the rules in
its `MAINTENANCE.md` (`assets/MAINTENANCE.template.md:11-22`), and the agent read it in every
smoke run.

| Rule | Stated in `SKILL.md` | Case needed to reach it | Reachable in `claude plugin eval`? | Drop mutant | Invert mutant |
|---|---|---|---|---|---|
| 1 one job per run | 4, 16, 337 | Two or more due jobs | Needs git writes | Likely equivalent: 3 statements + catalog + `due` prints one `next` line | Killable if a grader counts job branches or run records |
| 2 relative overdueness | 5–6, 208–212, 217 | Oldest job ≠ highest score | Needs git writes | Likely equivalent: `maintenance-runs.py due` decides | Killable only if the mutant also drops the script call |
| 3 skip open-PR job | 53–55, 64–80, 201–205, 252–256 | An open `maintenance/<job>-…` PR | No: needs GitHub or a stand-in | Likely equivalent: 4 statements | Killable once reachable (M3 shows the shape) |
| 4 exactly one PR | 16, 258, 279, 342 | Any run to the end of step 5 | No: needs GitHub or a stand-in | Likely equivalent: 4 statements + catalog | Killable once reachable: count `POST …/pulls`, forbid a push to `main` |
| 5 diff < 300 lines | 6, 237–239 | A job whose natural diff exceeds 300 lines | Needs git writes; large fixture | Unclear: 2 statements + catalog | Killable with a grader on the diff size written to a file |
| 6 behaviour never changed | 6, 245–248, 338 | A finding that tempts a code fix | Needs git writes | Unclear: 3 statements + catalog + `jobs.md` | Killable with `tool_used Edit` on code paths, max 0 |

## Estimate for `maintenance-run`

- **Cases.** At least one per rule: 6. Each needs its own fixture and must run to the end of
  step 5, so it needs a GitHub stand-in. Candidates for the stand-in: a fake `gh` early on
  `PATH` (the run inherits `PATH` [1]; untested), or a GitHub MCP server shipped in the plugin
  so it can be mocked [1] (a product change). Grading the attempted command in the transcript
  works without either, as M3 showed for `gh api`.
- **Runs.** 3 per case, the default [1]. The two P1 mutants split cleanly 2–0 and 0–2, but
  that was a 4-to-7-turn path. Longer runs are noisier, and three runs is a floor, not a
  measured need.
- **Which mutants die.** Inversions at a reached step: likely, from one case. Deletions of a
  rule: mostly equivalent, whatever the suite size, while the rule is restated. To make them
  meaningful, mutate a rule at all its statements at once (a rule-level mutant), or judge such
  survivors as equivalent by design.
- **Cost per mutant** = 6 cases × 3 runs × C_full, with `--ablation none` (the baseline arm
  would double it [1]). C_full was not measured. Floor: 18 × $0.17 ≈ $3.10 and about 3 min
  sequential, less with `-j` up to 8 [1]. Rules 1–6 × drop and invert = 12 mutants, so at
  least about $37 per full pass, likely a multiple of that.
- **Kill rule.** Mutant killed = at least one case below `--threshold` in a run with no
  `error`. Read `cases[].arms.with[].error` and count API-error runs apart from kills, as the
  map does for errors elsewhere [1].

## For the map (#185)

- Treat skills as "eval suite first": no suite exists, and the harness cannot reach the
  GitHub steps yet.
- Before deciding go, run one full case on a non-root machine or a GitHub Actions runner. It
  answers two open questions: does the workspace accept writes there, and what does one full
  run cost (C_full)?
- Decide the GitHub stand-in (fake `gh` on `PATH`, a mocked MCP server, or transcript-only
  grading) before writing cases for rules 3 and 4.
- Decide whether deletion mutants of a restated rule count. If the restatement is deliberate
  defence in depth, drop mutants are equivalent by design and only inversions or rule-level
  mutants make sense.

## What I could not verify

- Why sandboxed Bash could not write anywhere in this container. The docs say the workspace
  is writable. It may be the root user or the container. Not tested on another machine.
- The cost, turns and stability of a full `maintenance-run` case. No case got past
  precondition 5 here.
- Whether a fake `gh` on `PATH` works inside the eval sandbox.
- promptfoo and Inspect AI were not run (the execution budget went to `claude plugin eval`).
  Their rows come from their docs and source.
- Whether Inspect's `skills` option can serve a plugin skill that calls
  `${CLAUDE_PLUGIN_ROOT}/assets/...` scripts.
- Costs are the harness's list-price estimates. This session's billing is host-managed, so
  what was actually billed is unknown.

## Sources

1. Claude Code docs, "Test plugins with evals" (fetched as Markdown 2026-11-24): https://code.claude.com/docs/en/plugin-evals.md. Also `claude plugin eval --help` and `claude plugin eval init --bare` output, Claude Code 2.1.331.
2. Claude Code docs, "Sandboxing", filesystem table and "Protected paths": https://code.claude.com/docs/en/sandboxing.md
3. promptfoo docs, Claude Agent SDK provider: https://github.com/promptfoo/promptfoo/blob/main/site/docs/providers/claude-agent-sdk.md
4. promptfoo docs, command line (`--repeat`, `--no-cache`, exit code 100): https://github.com/promptfoo/promptfoo/blob/main/site/docs/usage/command-line.md
5. promptfoo docs, deterministic assertions (`skill-used`, `trajectory:*`): https://github.com/promptfoo/promptfoo/blob/main/site/docs/configuration/expected-outputs/deterministic.md
6. inspect_swe docs, overview: https://github.com/meridianlabs-ai/inspect_swe/blob/main/docs/index.qmd
7. inspect_swe docs, `claude_code()` options: https://github.com/meridianlabs-ai/inspect_swe/blob/main/docs/claude_code.qmd
8. Inspect AI docs, `skill()` tool: https://github.com/UKGovernmentBEIS/inspect_ai/blob/main/docs/tools-standard.qmd
9. Inspect AI docs, `--epochs` and reducers: https://github.com/UKGovernmentBEIS/inspect_ai/blob/main/docs/options.qmd
10. Claude Code changelog (`claude plugin eval` entries under 2.1.269 to 2.1.327): https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md
11. npm registry: `npm view @anthropic-ai/claude-code time`, `npm view promptfoo`, `npm view @anthropic-ai/claude-agent-sdk version` (2026-11-24).
12. PyPI JSON API: https://pypi.org/pypi/inspect-ai/json, https://pypi.org/pypi/inspect-swe/json
13. promptfoo provider source, cache key with `plugins` resolved to paths (lines 1733–1736): https://github.com/promptfoo/promptfoo/blob/main/src/providers/claude-agent-sdk.ts
