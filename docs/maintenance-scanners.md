# Notes on the scanners in this repository

Moved out of `MAINTENANCE.md` to keep it under the file-token limit; a maintenance run reads
this file together with the catalog.

`scripts/maintenance-scan.sh` keys its package checks off `DESCRIPTION` (R) and
`pyproject.toml` / `requirements.txt` (Python) **at the repository root**, and this repo has
none of them. The one exception is the `deps-audit` Python vulnerability check, which also
audits `requirements*.txt` and `*.requirements.txt` files at any depth (#374); this repo has
none of those either. So the scanners cover only part of each job here:

- `dead-exports` stops with exit 3 ("Nothing to scan").
- `deps-audit` prints `[skipped]` for the R and Python package audit and runs only the
  Renovate/Dependabot check. Here that check also reads the newest Dependabot update runs
  with `gh` (#146): a `[finding] Dependabot:` line means Dependabot is configured but not
  working, so the pin bumps in `.github/workflows/` it should do are not covered and the run
  reports them that way.
- `test-flakiness` greps `test/` and `tests/` as in any repo.
- `mutation-survivors` does not key off the package files: it takes the `mutation-survivors`
  Backlog files, the sources changed since its last run (30 days on the first run) and the
  sources of changed tests. The only R source is `maintenance-mutation-r.R`, the driver of
  the R backend, and `scripts/` links no R backend, so a run with it in scope prints
  `[blocked] r: tool missing - ...`. That is no coverage by design: report it, do not file it
  as an environment problem.

A run must treat exit 3 and `[skipped]` as "no tooling coverage", not as "nothing found", and
say so in the report instead of inventing findings by hand.

The catalog-relevant analogues in this repository are:

| Job | What it means here |
|---|---|
| `deps-audit` | the SHA-pinned actions in `plugins/repo-maintenance/assets/ci/*.yml` that ship to every target repo (newer releases, advisories, breaking changes), the minimum tool versions named in `plugins/repo-maintenance/README.md` (uv 0.11.22+ for `uv audit`), the zizmor `version` pinned in `assets/ci/github-maintenance-gate.yml` (Dependabot bumps the action SHA, not this input), the ruff and bandit versions the two maintenance gates in `assets/ci/` pass to `uvx` (ruff equals the `ruff-pre-commit` rev in `plugins/repo-maintenance/skills/prek-hooks/references/fragments/python.yaml`; `tests/test_gate_template.py` keeps them in step), and the Bats release tags pinned in `plugins/repo-maintenance/skills/prek-hooks/references/fragments/bats.yaml` and vendored under `test/bats/` (newer tags via `git ls-remote --tags`; Dependabot does not cover them, its submodule updates track the branch head) |
| `doc-drift` | both READMEs and `SKILL.md` against what `assets/` actually contain (job list vs. template, gate list vs. `assets/ci/`, scanner jobs vs. `maintenance-scan.sh`) |
| `agent-doc-drift` | `AGENTS.md`, `GLOSSARY.md`, `docs/adr/` and `docs/agents/` against the repo: the workflows `AGENTS.md` names exist in `.github/workflows/` and pin one agents commit (`tests/test_factory_callers.py`), the labels in `docs/agents/triage-labels.md` exist (checked as `agent-doc-drift.md` says), the jobs and run records the docs name exist (`maintenance-runs.py due`), the routines' paths and commands run, and each ADR's status matches the code. A rule the factory in fabiandistler/agents breaks is a report finding filed there |
| `dead-exports` | assets, scanner sub-commands or catalog jobs nothing references |
| `error-edges` | `maintenance-scan.sh` with its job siblings `maintenance-scan-update-automation.sh` (the whole `deps-audit` job: its `check_status` calls, `pip_audit_requirements` and `dependabot_check`) and `maintenance-scan-mutation.sh`, `maintenance-new-deps.py`, `maintenance-r-advisories.py`, `maintenance-instruction-unicode.py` and `maintenance-assets.py` (with `maintenance_assets/`) paths that turn a failure into an empty result |
| `test-flakiness` | `tests/test_python_eol.py`, `tests/test_plugin_manifests.py`, `tests/test_gate_*.py`, `tests/test_r_advisories.py`, `tests/test_new_deps.py`, `tests/test_instruction_unicode.py`, `tests/test_review_workflow.py`, `tests/test_report_auto_merge.py`, `tests/test_factory_*.py`, `tests/test_assets_*.py`, `tests/test_mutation_python*.py`, `tests/test_runs_*.py`, `tests/test_scan_*.py`, `tests/test_docs_*.py` and `tests/test_eval_*.py` (offline unittests) and the Bats suite `test/*.bats`, all part of the baseline; `test/setup-hooks.bats` calls `prek update`, which needs network and only warns without it |
| `perf-quickwins` | runtime of `maintenance-new-deps.py` (one HTTP call per package) |
| `semantic-duplication` | the same rule stated in several places (README, plugin README, SKILL.md, template) |
| `hotspots` | the Python assets (`maintenance-*.py`, `maintenance_assets/`, the mutation helpers) and the Bash scripts (`maintenance-scan*.sh`, `maintenance-mutation-bash`, the scripts under `skills/*/references/`, `scripts/maintenance-baseline.sh`); the symlinks under `scripts/` count as their target under `plugins/repo-maintenance/`. The one R source, `maintenance-mutation-r.R`, has no complexity here unless `cyclocomp` is installed. Rule texts (`SKILL.md`, `jobs.md`) change most often but are no source: they are not candidates |
| `mutation-survivors` | Bash sources against `test/*.bats` (bashtion through `scripts/maintenance-mutation-bash`), Python sources against the unittests under `tests/` (cosmic-ray through `scripts/maintenance-mutation-python`), R not at all (see the note on the scanners above). Most of those tests run the assets as subprocesses, so expect `[mutation] not mapped` lines |
| `asset-drift` | the one scanner job whose scanner is `maintenance-assets.py check`, not `maintenance-scan.sh`. Report only: run the in-tree scanner `python3 plugins/repo-maintenance/assets/maintenance-assets.py check --ci github`. This repo has no `maintenance/assets.lock` and gets none, so `update` is not run. A run here reports these lines: the scanner and mutation scripts under `scripts/` are symlinks, skipped; `unlocked scripts/hooks/check-file-tokens.sh` matches the plugin, and only `update` would lock it; `absent scripts/maintenance-instruction-unicode.py`, because the gate runs the plugin's copy (#127); `unknown` for the adapted gate; `missing-hook shfmt` from the prek fragment `shell.yaml`, because `.pre-commit-config.yaml` builds `shfmt-src` from source instead; and a `summary` line that counts 1 for `update` or `append-jobs` and 3 to report. What remains is `MAINTENANCE.md` against `assets/MAINTENANCE.template.md`: a `missing-job` is appended in a PR, a `changed-job` or `changed-question` is reported |
