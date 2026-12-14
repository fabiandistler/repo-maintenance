# Hotspots

The `hotspots` job's evidence rules and abort criteria. Its row and open question are in
the catalog template, like every job's.

A file that changes often and is hard to read costs on every change; a file that changes
often and is simple is just busy. Churn alone and complexity alone list the wrong files, and
neither says which kind a file is: only reading it does.

**Churn window:** the commits since the job's last run (its `last` date in the
`maintenance-runs.py due` output); on the first run, without a run record, the last 90 days.
A run record whose output names `shallow clone` counted no churn and does not move the
window: then the window starts at the newest record that does not name it (*Full history*
in [Job details](jobs.md)).
Churn of a file is the number of commits in the window that touch it:

```bash
git log --since=<window start> --no-merges --format= --name-only -- '*.R' '*.py' '*.sh' '*.bash' \
  | sort | uniq -c | sort -rn
```

Count on the full history: apply *Full history* at the top of [Job details](jobs.md)
before this command. Count only sources that still exist at `HEAD`; tests, generated files, lock files and
vendored code are not candidates. A Bash script without an extension counts when its
shebang names `bash` or `sh`: add it with `git log -- <path>`.

**Complexity measure per language**, per function, from tools that run read-only:

- Python: cyclomatic complexity from ruff's mccabe rule,
  `uvx ruff check --isolated --select C901 --config 'lint.mccabe.max-complexity = 0' --output-format concise <file>`;
  each line names a function, its line and its complexity (`` `f` is too complex (7 > 0) ``).
- R: cyclomatic complexity from lintr,
  `Rscript -e 'print(lintr::lint("<file>", linters = lintr::cyclocomp_linter(1L)))'`; it needs
  the `cyclocomp` package. Functions of complexity 1 are not listed.
- Bash: no tool measures it, so count the decision points per function by hand: each `if`,
  `elif`, `case` branch, `while`, `until`, `for`, `&&` and `||`, plus one. Code outside any
  function counts as one more function, or one per arm of a top-level `case` dispatcher.
  Name the count as a count, not as a tool result.

A language whose tool is missing (no `uvx`, no `Rscript` or no `cyclocomp`) has no
complexity: report it as no coverage for that language, not as simple code.

**Rank** each file by churn times the complexity of its most complex function, and read the
top five (fewer if fewer files changed). Read each one at `HEAD` and the commits of the
window that touched it (`git log --since=<window start> -p -- <file>`, or `git log -L
:<function>:<file>` for one function).

**Verdict per hotspot**, with its evidence:

- **refactor** - the commits keep changing the same complex function for different reasons,
  or fix bugs in it, or the same change had to be made in several branches of it. Evidence:
  the commit count, the function and its lines (`file:line`), its complexity, the commits
  (short SHA and subject) that show the pattern, and the change that would pay off: which
  part moves where, and which of those commits it would have made smaller.
- **leave** - busy but healthy: the commits add new cases to a flat list, change data or
  text, or each touch a different simple function. Evidence: the commit count, the
  locations, and the reason in one sentence.

**No evidence, no finding.** A high rank is not a verdict: a hotspot without the commits
read gets none and is not reported. A window with no commit to a source is `Nothing found.`
with the window named, not a reason to widen it.

**No PR** - a refactor risks a behavior change: each refactor verdict goes into
`maintenance/reports/<YYYY-MM-DD>-hotspots.md`, and SKILL.md step 6 files it as an issue.
The leave verdicts stay in the report, so the next run can see why a file was left.
