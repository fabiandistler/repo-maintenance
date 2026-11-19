# Does mutmut 3.x run on this repo's unittest suite, scoped to one file?

Research for #167 (map: #165). Researched 2026-11-19 against `origin/main` at `0bf606c`.
This branch is never merged; the hand run itself is #168.

## Answer

**No, mutmut 3 does not fit.** It generates mutants for one file, but it cannot run them
against this repo's tests. Two blockers, both reproduced below:

1. **The tests reach the asset through a subprocess.** `tests/test_runs_due.py` runs
   `maintenance-runs.py` with `subprocess.run([sys.executable, RUNS_SCRIPT, ...])`.
   `test_runs_migrate.py` reuses that helper. mutmut 3 finds out which tests cover which
   function by recording trampoline hits in the pytest process. In a child process
   the trampoline crashes, and even if it did not, the hits would never reach mutmut.
2. **mutmut names a module after its path from the project root, but the tests import it
   under another name.** For mutmut, `plugins/repo-maintenance/assets/maintenance_assets/catalog.py` is
   `plugins.repo-maintenance.assets.maintenance_assets.catalog`. The tests import it as
   `maintenance_assets.catalog` (`tests/asset_support.py` puts the assets directory on
   `sys.path`). mutmut stops with "tests recorded trampoline hits but none match any
   mutant key", even for a test that calls the code in-process.

What does fit:

- **cosmic-ray 8.9.0** (recommended for #168). It mutates the file on disk and runs any
  test command, so the plain `python3 -m unittest` call from the baseline works unchanged
  and the subprocess sees each mutant. It also mutates module-level code. Smoke-tested:
  a session initialises, the baseline passes, and single mutants are killed.
- **fermut 0.8.1**, with the pytest runner. It runs each mutant from a mirrored copy of the
  project, so subprocess tests see it. Smoke-tested on a 5% sample: 26 mutants, 19 killed,
  7 survived. Its `unittest` runner fails on this repo, and fermut is pre-1.0 alpha.

Pytest itself is not the problem: it collects the unittest classes unchanged.

## Findings

### Repo facts that decide it

| Fact | Source |
|---|---|
| `maintenance-runs.py` is only reached by subprocess: `run_runs()` calls `subprocess.run([sys.executable, str(RUNS_SCRIPT), *args], ...)`. | `tests/test_runs_due.py:23-30` |
| `test_runs_migrate.py` uses that helper (`from tests.test_runs_due import RunsRepo, run_runs`). `test_runs_sunset.py` reads Markdown files and runs no asset code. | `tests/test_runs_migrate.py:13`, `tests/test_runs_sunset.py:17-35` |
| In-process imports go through `sys.path.insert(0, str(SCRIPT.parent))` and then `from maintenance_assets import asset_list, catalog, lock`. | `tests/asset_support.py:23-26` |
| `maintenance-runs.py` (226 lines) is the CLI: argparse, dispatch and output. The `due` scoring, run records and migration logic live in `maintenance_assets/runs.py` (184 lines) and `migrate.py` (175 lines). | `plugins/repo-maintenance/assets/maintenance-runs.py:19-20,38-53` |
| Module-level code in `maintenance-runs.py`: imports, the `HELP_EPILOG` string, and the `if __name__ == "__main__":` guard. | `maintenance-runs.py:29-66,225-226` |
| `tests/` has no `__init__.py`. The tests import `tests.asset_support` as a namespace package from the repo root. | `ls tests/` |
| There is no `pyproject.toml` or `setup.cfg` in the repo, so any mutmut config would be a new file. | `ls` at the repo root |

### Does pytest collect the unittest classes unchanged?

Yes. Measured with `uv run --no-project --with pytest -- python -m pytest -q`, pytest 9.2.0
and Python 3.13.18:

- `tests/test_runs_*.py`: 28 passed, plus 3 subtests. `python3 -m unittest` on the same
  files also runs 28 tests.
- All of `tests/`: 213 passed, plus 131 subtests, in 15 s.

Pytest runs `unittest.TestCase` classes and their `subTest` blocks with no conftest and no
changes. mutmut 3 only runs pytest: `get_mutant_runner()` always builds a `PytestRunner`
(`mutmut/workers/isolation.py:951` in the 3.8.1 sdist). The `__main__.py` source has a
TODO to make the runner configurable. fermut's comparison table lists "pytest, unittest" as
mutmut's runners (fermut `docs/concepts/landscape.md`). That is wrong for 3.8.1: unittest
classes only run because pytest collects them.

### mutmut 3.8.1: what it does here

Current release: **3.8.1, 2026-10-28**, classifier "4 - Beta", Python >=3.10 (PyPI JSON).

**Config for one file and a test selection.** These keys are documented in the
README ("Configuration", "Exclude files from mutation"). The `source_paths` and
`only_mutate` keys exist since 3.6.0, when `paths_to_mutate` was renamed and `tests_dir` was
deprecated (HISTORY.rst 3.6.0):

```ini
# setup.cfg (mutmut reads [tool.mutmut] in pyproject.toml first, then [mutmut] in setup.cfg)
[mutmut]
source_paths=plugins/repo-maintenance/assets/
only_mutate=plugins/repo-maintenance/assets/maintenance-runs.py
pytest_add_cli_args_test_selection=
    tests/test_runs_due.py
    tests/test_runs_migrate.py
    tests/test_runs_sunset.py
also_copy=
    MAINTENANCE.md
    maintenance/
    plugins/repo-maintenance/README.md
```

`source_paths` must be the whole assets directory. mutmut copies only the `source_paths` and
`also_copy` into `mutants/`, and runs pytest from there (`mutmut/utils/file_utils.py`
`copy_src_dir`, `mutmut/runners/harness.py`, which uses `change_cwd("mutants")`).
`tests/asset_support.py` computes `ROOT` from its own location, so the copied tests need the
template, the other scripts and the catalog files inside `mutants/`. `tests/`, `test/`,
`setup.cfg` and `pyproject.toml` are always copied (`configuration.py` `_load_config`).

**Smoke run 1: `maintenance-runs.py` with `tests/test_runs_*.py`.** This was run in a
throwaway copy of `origin/main`:

```sh
uv run --no-project --with mutmut==3.8.1 --with pytest -- mutmut run
```

- Mutant generation works: `only_mutate` limited it to the one file, and 392 mutants were
  generated (166 of them in `parser()`, mostly help strings).
- The stats run fails on the first test, and mutmut exits 1 with "failed to collect stats.
  runner returned 1". The child `python maintenance-runs.py` runs the trampolined copy. Its
  trampoline sees `MUTANT_UNDER_TEST=stats` in the inherited environment and calls
  `record_trampoline_hit()`. That loads the mutmut config from the child's cwd, which is the
  test's temporary Git repo, and raises `FileNotFoundError: Could not figure out where the
  code to mutate is`.
- The source confirms the hits could not be used anyway. `record_trampoline_hit` adds to the
  in-memory `state()._stats` of the current process (`mutmut/stats.py:150-173`), and only
  the pytest process's `StatsCollector` reads it (`harness.py` `run_stats`). mutmut has no
  channel from a child process.

**Smoke run 2: an in-process call.** This was a scratch-only test file that calls
`catalog.parse_catalog()` directly, with `only_mutate` set to `maintenance_assets/catalog.py`:

```
Stopping early, because tests recorded trampoline hits but none match any mutant key.
Recorded keys (e.g.): ['maintenance_assets.catalog.x_parse_catalog']
Expected keys (e.g.): ['plugins.repo-maintenance.assets.maintenance_assets.catalog.x_append_jobs', ...]
```

mutmut builds the module name from the path relative to the project root, and strips only a
leading `src.` (`mutmut/utils/format_utils.py:61-68` `get_mutant_name`). The trampoline
activates a mutant only when `decorated_func.__module__` equals that name
(`mutmut/mutation/trampoline.py`, `if module != decorated_func.__module__`). The two can
match only in three cases: the code moves under `./`, `src/` or `source/` as an importable
package; the tests import it as `plugins.repo-maintenance...`, which is not a valid dotted
name; or the tests load it with `spec_from_file_location` under that exact name. For
`maintenance-runs.py` this is worse: the subprocess runs it as `__main__`, and the hyphen
makes the derived name unimportable.

A full run with existing tests on another asset hit blocker 1 again: the `TempRepo` setup in
`test_assets_catalog.py` runs `maintenance-assets.py` by subprocess.

**What mutmut 3 does not mutate.** These limits apply even if both blockers were gone:

- Module-level code. The README says "If you want to mutate code outside of functions, you
  can try using mutmut 2". Here that means `HELP_EPILOG` and the `__name__` guard;
  cosmic-ray found 8 mutants on line 225 alone.
- Decorated functions, except those with only `@staticmethod` or `@classmethod`
  (`mutmut/mutation/file_mutation.py:337-347`). This skips `@property` methods such as
  `JobDue.due` in `maintenance_assets/runs.py:146-148`, the `score >= 1` rule.
- Calls to `len` and `isinstance`, and the functions `__getattribute__`, `__setattr__` and
  `__new__` (`file_mutation.py:37,40`).
- Default arguments that are not names, numbers or strings (`file_mutation.py:330-335`).

mutmut 2 runs a test command against a mutated file on disk, so it would avoid both
blockers. Its last release is **2.5.1, 2024-08-15** (PyPI). It is unmaintained, so I did not
evaluate it.

### Diff scoping: mutmut, fermut, mutineer

| Tool | Version, date | Status | Diff scoping |
|---|---|---|---|
| mutmut | 3.8.1, 2026-10-28 | Beta | **No git-diff mode.** Since 3.7.0 it caches results per function by source hash and re-tests only mutants in changed functions and their callers (HISTORY.rst 3.7.0). It does this against its own `mutants/` cache, not against a base ref. You can select mutants by name with `mutmut run "module.func*"` (README "Wildcards"). |
| fermut | 0.8.1, 2026-11-18 (first on PyPI 0.3.0, 2026-08-31; 5 releases since 2026-10-20) | "Development Status :: 3 - Alpha". Its README says it is pre-1.0 and that the CLI, config and JSON report may change between `0.MINOR` releases. | **Yes:** `--diff-only <ref>` / `diff_only` restricts it to lines changed against the base ref, falling back to `origin/<ref>`. `since` restricts it to a commit or date (fermut `docs/reference/configuration.md`). |
| mutineer | 0.1.0.dev0, 2026-11-06 (only release) | A PEP 440 dev release, with no classifiers and no repository or author on PyPI. `uvx mutineer` resolves it anyway, because no final release exists. | **Yes**, for changed functions from `git merge-base <base> HEAD`. But it is built on mutmut (`requires_dist: mutmut<3.9,>=3.8`), so it has both blockers above. It reports changed module-level code and decorated functions as `unmeasured_change`, and its rules ledger needs `@pytest.mark.rule` marks (mutineer PyPI README). |

Neither fermut nor mutineer is past pre-release in the sense #165 needs. mutineer is
literally a `.dev0`. fermut publishes final 0.x versions, but calls itself pre-1.0 alpha and
changes weekly.

### fermut 0.8.1 on this repo (smoke)

Smoke-tested with `uvx fermut@0.8.1`, in a throwaway copy:

- `runner = "unittest"` fails at the baseline with `ImportError: Start directory is not
  importable: '.../project/tests'`. fermut runs `python -m unittest discover`, and
  `tests/` has no `__init__.py`. Adding one would change the repo, so I did not try it.
- `runner = "pytest"` works. A uv venv with pytest, coverage and pytest-cov was passed as
  `python`, and `pytest_args = ["-k", "test_runs_"]` selected the tests. The baseline was
  green in 5.4 s. fermut generated 704 mutants; 388 were left after the default profile
  skipped 299 parity, 11 experimental and 6 profile mutants. A `--sample 0.05` run tested
  26: **19 killed and 7 survived**, in 18 s on 4 CPUs. The verdicts were identical with
  schemata on and off (`--no-schemata`). The 7 survivors are mostly argparse help strings.
- I ran with `--no-ty-filter` for speed, so I did not verify that the embedded ty
  pre-filter works on these scripts.

### cosmic-ray 8.9.0 on this repo (smoke)

The current release is **8.9.0, 2026-11-10**, classifier "4 - Beta" (PyPI). It mutates the
target file in place, runs `test-command` as a shell command, and restores the file. The
`local` distributor runs mutants one at a time (`cosmic_ray/distribution/local.py`).

- `cosmic-ray init`: **123 mutants** for `maintenance-runs.py`, 115 inside functions and 8
  at module level (the `__name__` guard). Adding `maintenance_assets/runs.py` as a second
  `module-path` adds 189, including the `@property` `due`. cosmic-ray's default operators do
  not mutate strings, so the help-text noise from fermut and mutmut is absent. That also
  means string bugs go unseen.
- `cosmic-ray baseline` with plain `python3 -m unittest tests/test_runs_*.py` passed.
- `cosmic-ray mutate-and-test` on `args.verb == "due"` → `is not` in `main()` was
  **killed**, in 2.8 s. The same was true for `score >= 1` → `> 1` in
  `maintenance_assets/runs.py` (`JobDue.due`). So the subprocess sees the on-disk mutant,
  including one in the imported package. Afterwards `git status` showed the source files
  restored.
- I did not run a full `exec`; that is #168. Measured at about 3 to 5 s per mutant,
  `maintenance-runs.py` alone should take roughly 6 to 10 minutes sequentially, and with
  `runs.py` added about 15 to 26 minutes.

## Commands for the hand run (#168)

Run in a throwaway copy. cosmic-ray edits the files in place, so a run that is killed
partway can leave a mutant in your checkout.

```sh
tmp=$(mktemp -d)
git archive origin/main | tar -x -C "$tmp"
cd "$tmp"
cat > cosmic-ray.toml <<'EOF'
[cosmic-ray]
# The CLI glue. Add "plugins/repo-maintenance/assets/maintenance_assets/runs.py"
# (as a list) to also cover the due/record logic the same tests exercise.
module-path = "plugins/repo-maintenance/assets/maintenance-runs.py"
timeout = 60.0
excluded-modules = []
# The tests use only the standard library and git; this is the baseline's own runner.
test-command = "python3 -m unittest tests/test_runs_due.py tests/test_runs_migrate.py tests/test_runs_sunset.py"

[cosmic-ray.distributor]
name = "local"
EOF
uvx --from cosmic-ray==8.9.0 cosmic-ray init cosmic-ray.toml session.sqlite
uvx --from cosmic-ray==8.9.0 cosmic-ray baseline cosmic-ray.toml   # must exit 0
uvx --from cosmic-ray==8.9.0 cosmic-ray exec cosmic-ray.toml session.sqlite
uvx --from cosmic-ray==8.9.0 cr-report --show-diff --surviving-only session.sqlite
```

The fermut alternative is useful for comparing, or for trying `--diff-only`. It uses pytest
from a uv venv and leaves a `.fermut/` directory behind:

```sh
uv venv "$tmp/.venv-mut"
uv pip install --python "$tmp/.venv-mut/bin/python" pytest coverage pytest-cov
cat > fermut.toml <<EOF
source_root = "plugins/repo-maintenance/assets/maintenance-runs.py"
tests = "tests"
runner = "pytest"
pytest_args = ["-k", "test_runs_"]
python = "$tmp/.venv-mut"
EOF
uvx fermut@0.8.1 run            # add --sample 0.05 for a quick look, --diff-only main to scope
```

`-k test_runs_` matches on the module name. It selects the same 28 tests as the three
files.

## Could not verify

- A full `cosmic-ray exec` or a full fermut run: that is #168's job, and the survivor
  verdicts are not known.
- Whether fermut's `ty` pre-filter works on these hyphenated scripts; it was disabled in the
  smoke run.
- fermut's benchmark and parity claims against mutmut (its own docs, not reproduced).
- Who publishes mutineer: PyPI lists no author, repository or homepage.
- mutmut 2.5.1 on this repo (not tried; unmaintained since 2024-08).

## Sources

- PyPI JSON API, `https://pypi.org/pypi/<name>/json` for mutmut, fermut, mutineer,
  cosmic-ray and pytest: versions, upload dates, classifiers, `requires_dist`, and the
  READMEs for mutmut, fermut and mutineer.
- mutmut 3.8.1 sdist (`mutmut-3.8.1.tar.gz` from files.pythonhosted.org): `HISTORY.rst`,
  `README.rst`, `src/mutmut/{configuration,stats,__main__}.py`,
  `src/mutmut/runners/harness.py`, `src/mutmut/workers/isolation.py`,
  `src/mutmut/mutation/{trampoline,file_mutation}.py`,
  `src/mutmut/utils/{file_utils,format_utils}.py`.
- fermut docs at `https://github.com/KovantAI/fermut`, branch `main`:
  `docs/concepts/landscape.md` and `docs/reference/configuration.md`; also `fermut run --help`
  (0.8.1).
- cosmic-ray 8.9.0: CLI `--help` and `cosmic_ray/distribution/local.py` from the installed
  wheel.
- The smoke runs above, in a `git archive` copy of `origin/main` at `0bf606c`, with Python
  3.13.18 and uv 0.11.32.
