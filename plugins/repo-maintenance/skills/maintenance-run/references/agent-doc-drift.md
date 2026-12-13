# Agent doc drift

The `agent-doc-drift` job's evidence rules and abort criteria. Its row and open question are
in the catalog template, like every job's.

**Baseline:** green, as required by precondition 3. Red or missing -> report the drift
instead of correcting the documentation.

`doc-drift` covers README, vignettes and docstrings. This job covers the docs written for
agents and maintainers: `AGENTS.md` or `CLAUDE.md` at the repo's top level (and the files
they import), `GLOSSARY.md`, the ADRs (`docs/adr/`, or wherever the agent docs place them)
and the files under `docs/agents/`. Without any of them, every run is `Nothing found`, no
coverage (not "no drift"): retire the job with the cooldown `off`.

A claim is a statement a command can check:

- a path, file or directory the doc names: `test -e <path>` (`git ls-files` for a tracked
  file);
- a command the doc tells the reader to run: run it, in a temp copy of the tree if it
  writes, and keep the exit status and the first error line. A command that writes
  outside the tree (`gh api` other than `GET`, `git push`, issue or label changes, a
  deploy) or installs hooks is never run: check that its executable and arguments
  exist, or mark the claim `[not checked]` with the reason;
- a script, job, skill, workflow or Make target the doc names: the file that defines it
  (`maintenance-runs.py due` for a catalog job, the workflow file, the `Makefile`
  target line, the `SKILL.md` front matter); a `git grep` hit counts only in that
  defining file, never in the doc being checked;
- a label: `gh api --paginate "repos/{owner}/{repo}/labels" --jq '.[].name'` (or the
  tracker the doc names); only a failed call makes it `[not checked]`, not a finding;
- a cross-reference: the linked file and its anchor exist;
- an ADR's status: the decision it states is (`accepted`) or is no longer (`superseded`,
  `deprecated`) what the code does, shown by `git grep` for the construct it names.

**Evidence rule: one command per claim.** Each finding names the doc, the line, the claim,
the command and its output. A claim no command can check (a style rule, a rationale) is
not a finding. Reading the doc and judging it plausible is no evidence.

**Only these docs are touched, never code.** A claim the code broke, where the doc states
what the code should do (a rule, an ADR still `accepted`), is a code finding: it goes into
`maintenance/reports/<YYYY-MM-DD>-agent-doc-drift.md` in the same PR, not into the diff,
and SKILL.md step 6 files it as an issue. A doc that names something removed on purpose is
corrected in the doc.
