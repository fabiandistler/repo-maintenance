# Review standards

Repository-specific review criteria for the factory review and the maintenance PR review.
Both read this file from the default branch. The agents pin in
`.github/workflows/pr-review.yml` supplies the shared code review conventions.

## How findings are reported

For this repository, **API surface** includes everything shipped under
`plugins/repo-maintenance/` (assets, skill procedures, the catalog template and CI gates),
the CLI flags, exit codes and output formats of shipped scripts, the manifests, workflow
triggers and permissions, and any path another file finds by name. A shipped change reaches
each target repository at its next plugin update (see *Updates* in `README.md`).
Report findings about the PR's overall size or scope first, under the cost class `PR`.

## Already decided by CI

Do not report what these catch; a red check already says it. Sources: `MAINTENANCE.md`
(*What does NOT belong in this catalog*, *Baseline*), `.pre-commit-config.yaml`, `ruff.toml`.

- Secrets: gitleaks.
- Python: ruff with its defaults plus `E501` at 100 characters, ruff-format, ty.
- Shell: shellcheck at severity warning plus SC2086 (quoting), shfmt with `-i 2 -ci`.
- Text files: trailing whitespace, final newline, YAML and TOML syntax, merge-conflict
  markers, shebang and executable bit in agreement, at most 5000 tokens (bytes / 4) per file.
- Invisible characters in instruction files: the `invisible characters in instruction files`
  step of maintenance-gate.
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
   workflow by `tests/test_review_workflow.py`. The factory callers pin one commit on
   `fabiandistler/agents` `main`, not a release, so their comment names the branch in two words,
   `# agents main`: zizmor's online `ref-version-mismatch` audit reads a one-word comment after
   a SHA as a version. The comment has no date, because Dependabot bumps them all in one PR
   and leaves it as it is. Guarded by `tests/test_factory_callers.py`.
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
   empty list, a skipped section or exit 0 is a finding. A `[blocked]` or failed run also
   keeps the job's state: its Backlog entries stay, and its run record does not move the
   window the next run starts from, for every job the block applies to. Sources: PR #404;
   `plugins/repo-maintenance/skills/maintenance-run/SKILL.md` (open-PR check),
   `docs/maintenance-scanners.md` (error-edges row and the note on exit 3 and `[skipped]`).
8. **Docs follow the change.** A change that adds, removes or renames a job, gate, check,
   script, asset or top-level path updates the places that list it: both READMEs (the
   repository layout table included), `SKILL.md`, the catalog template. Source:
   `docs/maintenance-scanners.md` (doc-drift row).
9. **Maintenance rules reference their catalog entry.** A copy of a job or scanner rule in a
   second skill, template or repository guide is a finding (judgement call). Source:
   `docs/maintenance-scanners.md` (semantic-duplication row).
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
