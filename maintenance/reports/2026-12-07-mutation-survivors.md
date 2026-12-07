# mutation-survivors report - 2026-12-07

First run of the pilot job (#236). Scope: the Bash and Python sources changed in the last
30 days, plus the sources of the changed tests (no earlier run record, Backlog empty).
Main at `6d17ab7`. Report only: the run writes no tests.

Baseline: `scripts/maintenance-baseline.sh` -> `baseline: 8/8 passed`.

Scanner: `scripts/maintenance-scan.sh mutation-survivors`, exit 6.

```text
[mutation] python: planned 82 | assertion 45 | crash 16 | timeout 0 | tool-error 0 | survived 21 | filtered 0 | elapsed 589s
[skipped] bash: baseline suite red: plugins/repo-maintenance/skills/prek-hooks/references/check-file-tokens.sh
[blocked] r: tool missing - maintenance-mutation-r next to the scanner
```

Coverage of this run:

- **Python:** one file, `plugins/repo-maintenance/assets/maintenance_assets/asset_list.py`
  (82 mutants, 21 survivors). The other 16 Python sources in scope did not fit the
  300-mutant budget and are deferred.
- **Bash:** no coverage. The backend skipped the whole language (finding 3); all 10 Bash
  sources in scope are deferred.
- **R:** no coverage, by design. `scripts/` links no R backend in this repo (see
  `MAINTENANCE.md`, *Notes on the pre-stages*), so this is not filed as an environment problem.
- 27 changed tests printed `[mutation] not mapped`. That is expected here: most tests run the
  assets as subprocesses, and their names do not start with a source's stem.

The 27 deferred files are in `## Backlog` of `MAINTENANCE.md`, one
`- mutation-survivors: <path>` bullet each, so the next run takes them first.

## Findings

### 1. Asset selection by CI system is not pinned for the Python and GitHub-only assets

- Where: `plugins/repo-maintenance/assets/maintenance_assets/asset_list.py:114`, `:125`,
  `:144`, `:149`, `:156`, `:164` (the `applies` lambdas of `maintenance-new-deps.py`,
  `maintenance-python-eol.py`, the GitHub gate, `github-deps-audit.yml`,
  `github-new-deps.yml` and `github-python-eol.yml`).
- Evidence: 17 survivors, each reproducible with the `reproduce:` command the scanner
  prints (`cosmic-ray mutate-and-test ... asset_list.py <operator> <n>`):
  - `r.ci == "github"` -> `r.ci >= "github"` survives at `:114`, `:125`, `:149`, `:164`. Under
    `--ci none` ("none" > "github") a Python repo would get the GitHub workflows and scripts.
  - `r.ci == "github"` -> `r.ci <= "github"` survives at `:114`, `:125`, `:144`, `:149`,
    `:156`, `:164`. Under `--ci azure` the repo would get `.github/workflows/maintenance-gate.yml`
    and the other GitHub workflows.
  - `r.ci == "github"` -> `r.ci is not "github"` survives at `:114`, `:125`, `:149`, `:164`:
    the selection is inverted, so a GitHub repo with `pyproject.toml` loses those assets.
  - `and` -> `or` survives at `:114`, `:125`, `:164`: a GitHub repo without Python markers
    gets `maintenance-new-deps.py`, `maintenance-python-eol.py` and the Python EOL workflow.
- Why they survive: `tests/test_assets_copy.py` checks that the expected files are copied
  (`assertIn`), mostly under `--ci none` or for the R and Bats markers. No test copies into
  a Python repo under each CI system and compares the full set of copied targets.
- Test theme: one table-driven test over `CI_SYSTEMS` x {no markers, `pyproject.toml`,
  `pyproject.toml` + `.python-version`, `uv.lock`} that compares the copied target set with
  the expected set (`assertEqual`, not `assertIn`). It closes all 17 survivors.

### 2. Non-script assets are never checked to stay non-executable

- Where: `plugins/repo-maintenance/assets/maintenance_assets/asset_list.py:44`
  (`Asset.executable`), used by `maintenance-assets.py:224` ->
  `safe_write.create_file(..., asset.executable)`.
- Evidence: removing `@property` survives (`core/RemoveDecorator` 2). `asset.executable` then
  becomes a bound method, which is always truthy, so `copy` writes every asset, workflows and
  `MAINTENANCE.md` included, with mode 0755.
- Why it survives: `tests/test_assets_copy.py:96`, `:120` and `:234` assert 0755 for scripts;
  no test asserts that a copied file outside `scripts/` is not executable.
- Test theme: after `copy --ci github`, assert that `.github/workflows/maintenance-gate.yml`
  has no execute bit. One assertion closes the survivor.

### 3. The Bash backend skips all Bash files because one Bats file needs prek on PATH

- Where: `plugins/repo-maintenance/assets/maintenance-mutation-bash` (its baseline run of the
  mapped Bats files) and `test/check-file-tokens.bats:159`, `:172`, `:183`, `:194`
  (`command -v prek >/dev/null || fail "prek not on PATH"`).
- Evidence: the scan prints `not ok 18` to `not ok 21` of `test/check-file-tokens.bats`, each
  failing with `prek not on PATH`, then
  `[skipped] bash: baseline suite red: plugins/repo-maintenance/skills/prek-hooks/references/check-file-tokens.sh`,
  and defers all 10 Bash sources. `scripts/maintenance-baseline.sh:140` runs the same tests
  green because it runs Bats under `uv run --with "prek==$PREK"`. The backend runs Bats with
  the session's PATH, where `prek` is absent in this cloud routine.
- Impact: the job gives no Bash coverage in this repo's weekly routine, and a red suite of one
  source's tests skips every other Bash source too, so the Backlog keeps all 10 files.
- Proposal: either defer only the source whose mapped tests are red and go on with the other
  Bash files, or make prek available to the backend's Bats run the way the baseline does
  (for example by running the backend's Bats with the baseline's `uv run --with prek`).
  Related: #239 (Bash mutation testing with bashtion and Bats).

## Equivalent mutants

- `asset_list.py:18` and `:38`, `@dataclass(frozen=True)` -> `frozen=False` (`Repo`, `Asset`).
  No code assigns to a field, and no code hashes either class: no set, dict key or cache
  holds one (the only `set(` under `assets/` is `maintenance_assets/runs.py:182`, over job
  names). No test can tell the two apart through the CLI.
- `asset_list.py:169`, `r.ci == "azure"` -> `r.ci <= "azure"`. `--ci` is restricted to
  `CI_SYSTEMS` (`maintenance-assets.py:357`, `:363`, `choices=CI_SYSTEMS`); "github" and
  "none" sort after "azure", so the result is the same for every reachable value.
