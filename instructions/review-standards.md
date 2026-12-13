# Review standards

The standards axis of the automated review of maintenance PRs (#133, #136). The review reads
this file from the default branch, next to `instructions/maintenance-pr-review.md`; change it
by PR like any other file. The software factory's PR review, which reviews every other PR,
reads it from the default branch too (`standards_path` in `.github/workflows/pr-review.yml`,
#153).

It is a copy, not a link: the review runner cannot read the maintainer's home directory. Each
rule names the file in this repo it comes from, so a rule that drifts from its source can be
found. The maintainer's global coding standards were not available when this file was first
written; rules from them belong here, each with its source, added by PR.

## How findings are reported

These three conventions come from spec #133 (user stories 6 to 8).

1. **Every finding names its file and line**: the line in the new version of the file. Line
   `0` only when the finding concerns the PR as a whole, such as its size or its scope.
2. **Findings are ordered by cost to change later**, most expensive first:
   1. **API surface**: what a caller, a target repo or a scheduled run relies on. Here that is
      everything under `plugins/repo-maintenance/` that ships (assets, skill procedures, the
      catalog template, CI gates), the command-line flags, exit codes and output formats of
      the shipped scripts, the manifests, a workflow's trigger and permissions, and any path
      another file finds by name (the weekly routine prompt is found by its path). A shipped
      change reaches every target repo at its next plugin update (`README.md`, *Updates*).
   2. **Implementation**: code behind that surface that no caller sees.
   3. **Docs**: `README.md`, the plugin README, `GLOSSARY.md`, `docs/`.
   4. **Tests**: `tests/`, `test/`.

   Findings about the PR as a whole, cost class `PR`, come before all of these: they decide
   whether the PR should exist in this shape at all. A finding starts with its cost class:
   `PR`, `API surface`, `Implementation`, `Docs` or `Tests`.
3. **A complaint a linter could catch is reported once, as a missing CI gate.** Formatting,
   naming patterns, line length, import order and the like: one finding that names the tool
   or rule that would catch it and the first occurrence's file and line, never one finding
   per occurrence. If a gate listed below already covers it, do not report it: CI decides.

## Already decided by CI

Do not report what these catch; a red check already says it. Sources: `MAINTENANCE.md`
(*What does NOT belong in this catalog*, *Baseline*), `.pre-commit-config.yaml`, `ruff.toml`.

- Secrets: gitleaks.
- Python: ruff with its defaults plus `E501` at 100 characters, ruff-format, ty.
- Shell: shellcheck at severity warning plus SC2086 (quoting), shfmt with `-i 2 -ci`.
- Text files: trailing whitespace, final newline, YAML and TOML syntax, merge-conflict
  markers, shebang and executable bit in agreement, at most 5000 tokens (bytes / 4) per file.
- Invisible characters in instruction files: `instruction-unicode`.
- Workflows: zizmor and actionlint; action pins in `.github/workflows/` move with Dependabot.
- The plugin manifests declare no `version` (`tests/test_plugin_manifests.py`).

## Rules

A breach of a rule below is a finding that fails the PR. Where a rule needs judgement (is
this name a glossary term's avoided synonym, is this restatement a duplicate), say that the
finding is a judgement call; a judgement call alone does not fail the PR.

1. **Glossary vocabulary.** A domain concept is named with its term from `GLOSSARY.md`, not
   with a synonym the glossary lists under *Avoid*. Source: `docs/agents/domain.md`.
2. **ADR conflicts are stated.** A change that contradicts an ADR under `docs/adr/` says so
   and why. Source: `docs/agents/domain.md`.
3. **Actions are pinned to a full commit SHA with its version as a comment**
   (`uses: owner/action@<40 hex> # vX.Y.Z`). Source: the header of `.github/dependabot.yml`,
   which bumps the SHA-pinned actions and their version comments; guarded for the review
   workflow by `tests/test_review_workflow.py`. A reusable workflow of `fabiandistler/agents`
   has no release, so its comment names the branch and the pin's date in several words,
   `# agents main, YYYY-MM-DD`: zizmor's online `ref-version-mismatch` audit reads a one-word
   comment after a SHA, a bare date included, as a version. The eleven factory callers pin one
   commit; guarded by `tests/test_factory_callers.py`.
4. **Baseline tools are pinned.** `scripts/maintenance-baseline.sh` pins every tool version,
   and ruff and shellcheck take theirs from the hook revs in `.pre-commit-config.yaml`. An
   unpinned or second, diverging version is a finding. Source: `MAINTENANCE.md`, *Baseline*.
5. **A new unittest module is in the baseline.** The baseline's `unittest` check lists its
   modules by name; a new `tests/test_*.py` that is not added there (and to the list in
   `MAINTENANCE.md`, *Baseline*) never runs in CI. Sources: the `unittest` check in
   `scripts/maintenance-baseline.sh`, `MAINTENANCE.md`, *Baseline*.
6. **Tests stay offline and deterministic.** The unittests run offline; a time, randomness
   or network dependency is replaced at its source, never by loosening the assertion.
   Sources: `MAINTENANCE.md` (*Jobs*, question 5), the test-flakiness row of the table of
   analogues in `docs/maintenance-scanners.md`, the job reference (`test-flakiness`).
   The unittests also run outside the baseline: `mutation-survivors` runs the suite under
   `tests/` in a clean copy with the backend's interpreter, without the packages the
   baseline adds through `uv run --with`. A test that needs such a package fails without it
   only where the baseline says it is there and skips elsewhere, as
   `tests/test_mutation_python_pytest.py` does with `MAINTENANCE_BASELINE_PYTEST`; a test
   that fails without it everywhere is a finding. Source: `docs/maintenance-scanners.md` (the
   mutation-survivors row of the table of analogues), PR #335.
7. **A failure never becomes an empty result.** An error, a 403, missing auth or a page not
   fetched means the check failed, not "nothing found". Code that turns a failure into an
   empty list, a skipped section or exit 0 is a finding. Sources:
   `plugins/repo-maintenance/skills/maintenance-run/SKILL.md` (open-PR check),
   `docs/maintenance-scanners.md` (error-edges row and the note on exit 3 and `[skipped]`).
8. **Docs follow the change.** A change that adds, removes or renames a job, gate, check,
   script, asset or top-level path updates the places that list it: both READMEs (the
   repository layout table included), `SKILL.md`, the catalog template. Source:
   `docs/maintenance-scanners.md` (doc-drift row).
9. **A rule lives in one place.** A rule restated in a second file, instead of referenced,
   is a finding (judgement call). Source: `docs/maintenance-scanners.md` (semantic-duplication row).
10. **Instruction files are checked for invisible characters.** A new instruction file lies
    where the instruction-unicode gate scans, as its `--help` lists it (the docstring of
    `plugins/repo-maintenance/assets/maintenance-instruction-unicode.py`), or is named with
    `--include` in the gate. Sources: `MAINTENANCE.md` (*What does NOT belong*, invisible
    characters row), `GLOSSARY.md` (instruction file).
11. **A shipped contract change states its update order.** When one shipped asset reads what
    another writes (a record kind, an output line, an exit code) or calls a function another
    defines (its arguments), a change to that format
    either keeps an old copy of the reader working or says in the PR body which copy must be
    updated first and what an old copy does with the new output. `maintenance-assets.py
    update` replaces an unchanged copy but only reports an adapted one, so a target repo can
    run a new writer against an old reader. Source: `README.md` (*Updates*), PR #291, PR #398.
