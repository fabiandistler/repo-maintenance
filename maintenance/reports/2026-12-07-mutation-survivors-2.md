# mutation-survivors report - 2026-12-07 (second run)

Second run of the day, by owner override: the job ran this morning (#287) and its 30-day
cooldown was ignored for this run only. Purpose: evidence for #239 box 3, an unattended
auto-mode run of the Bash step after #291. Main at `78544d4`. Report only: the run writes
no tests.

Scope: the 27 `- mutation-survivors:` bullets of `## Backlog` (left by #287). No source
changed after today's run record, so the Backlog was the whole scope.

Baseline: `scripts/maintenance-baseline.sh` -> `baseline: 8/8 passed`.

Scanner: `scripts/maintenance-scan.sh mutation-survivors`, exit 0, 20:26-20:48 UTC.

```text
[mutation] python: planned 300 | assertion 113 | crash 120 | timeout 0 | tool-error 0 | survived 32 | filtered 35 (annotation 35) | elapsed 1307s
```

Coverage of this run:

- **Python:** one file, `plugins/repo-maintenance/assets/maintenance-assets.py` (the first
  Backlog bullet). Its mutants took the whole 300-mutant budget. 32 survivors.
- **Bash: the scanner did not run the Bash backend.** Python is first in the scope order and
  left a budget of 0, so `mutation_survivors` in `maintenance-scan-mutation.sh` skips the
  backend (`[ "$budget" -gt 0 ]`) and defers all 10 Bash sources. No `[skipped]`,
  `[blocked]` or `[not checked]` line: this is a budget deferral, not a red suite.
  See *Bash backend, run outside the scanner* below for a direct run in the same session.
- **R:** `maintenance-mutation-r.R` is in scope, but this repo links no R backend (see
  `MAINTENANCE.md`); it stayed deferred behind the budget.
- The other 15 Python sources and the 10 Bash sources did not fit and are deferred.

`## Backlog` now holds one bullet per `[mutation] deferred:` line: 26 bullets, the 27 from
#287 minus `maintenance-assets.py`.

## Findings

20 of the 32 survivors are test gaps, grouped in five themes. 12 are equivalent mutants.
Each survivor is reproducible with the `reproduce:` command the scanner prints
(`cosmic-ray mutate-and-test plugins/repo-maintenance/assets/maintenance-assets.py
<operator> <n> '... -m unittest discover -f -s tests'`).

### 1. The `check` summary counts are not pinned

- Where: `plugins/repo-maintenance/assets/maintenance-assets.py:260` and `:262`-`:265`
  (`to_apply` and `to_report` in `check_report`).
- Evidence: 11 survivors. `+ appendable` -> `^ appendable` (`:260`); `+ len(catalog)` ->
  `|`, `^`, `*` (`:263`); `- appendable` -> `+`, `|`, `^`, `*` (`:264`); `+ len(hooks)` ->
  `|`, `^`, `-` (`:265`).
- Why they survive: the summary is asserted only as `summary   1 for ...`
  (`tests/test_assets_catalog.py:62`, `to_apply` with no other drift) and `summary   0 ...,
  0 to report` (`tests/test_assets_lock.py:48`). No test has a repo where reported copies,
  catalog findings, missing jobs and hook findings are all non-zero at once, so the
  arithmetic between them is free.
- Test theme: one `check` case with at least one `adapted` copy, one `missing-job`, one
  `changed-job` and one `missing-hook`, asserting the exact summary line.

### 2. `update`: refusals for several paths and the writability check of outdated copies

- Where: `maintenance-assets.py:284` (`continue` after an unknown path) and `:292`
  (`replaced = [... if state == "outdated"]`, the targets passed to `write_refusals`).
- Evidence: 4 survivors. `continue` -> `break` (`:284`): with an unknown path first, the
  later paths are never checked, and the refusal lists only the first. `state == "outdated"`
  -> `>` (selects the `unlocked` copies instead), `<` (selects none) and `is not` (selects
  the `unlocked` copies) at `:292`: `write_refusals` then checks the wrong targets.
- Why they survive: no test calls `update` with an unknown path followed by another
  refused path, and no test makes `update` refuse because an `outdated` copy's target
  cannot be written (a symlinked parent, say).
- Test theme: `update` refusal messages. (a) `update <not-a-target> <adapted copy>` names
  both paths. (b) An `outdated` copy whose target `write_refusals` rejects is refused, and
  nothing is written.

### 3. A copy that matches the plugin but has a stale lock row

- Where: `maintenance-assets.py:172` (`"current" if row and row.sha256 == local else
  "unlocked"`).
- Evidence: `row.sha256 == local` -> `row.sha256 >= local` survives. A copy that equals the
  plugin but whose lock row holds a different hash (larger in string order) then reads as
  `current`, so `update` never refreshes the lock row.
- Why it survives: tests cover `current` (row matches) and `unlocked` (no row), not a row
  with a different hash next to a copy that matches the plugin.
- Test theme: one `check` case with a copy equal to the plugin and a lock row whose
  `sha256` is `f` x 64; expect `unlocked`.

### 4. CLI: required arguments and the `--help` description

- Where: `maintenance-assets.py:345`, `:349`, `:363` (`parser()`).
- Evidence: 3 survivors.
  - `add_subparsers(..., required=True)` -> `False` (`:349`): a call with no verb no longer
    stops at argparse's usage error (exit 2) but falls through to the `else` branch of
    `main` (`append_jobs`) and fails there with `AttributeError` on `args.dry_run`.
  - `check.add_argument("--ci", required=True, ...)` -> `False` (`:363`): `check` without
    `--ci` runs with `ci=None` instead of exiting 2.
  - `split(" - ", 1)[1]` -> `[0]` (`:345`): the `--help` description becomes the script
    name part of the docstring's first line; no test reads the description.
- Test theme: CLI usage errors and `--help` text: no verb -> exit 2; `check` without
  `--ci` -> exit 2; `--help` contains the docstring's description.

### 5. A git error leaks to stderr when the plugin is not a Git checkout

- Where: `maintenance-assets.py:128` (`own_commit`, `git cat-file -e HEAD:./...`).
- Evidence: `capture_output=True` -> `False` survives. Outside a Git checkout git prints
  `fatal: not a git repository (or any of the parent directories): .git` (checked by hand),
  which then lands on the user's stderr ahead of the script's own `NO_PLUGIN_SHA` message.
- Why it survives: `tests/test_assets_plugin_sha.py:82` uses `assertIn` on stderr, so an
  extra line passes.
- Test theme: in the no-plugin-SHA case, assert that stderr holds only the script's message
  (no `fatal:` line).

## Equivalent mutants

| Line and mutant | Why no test can tell it apart |
| --- | --- |
| `:131` `returncode != 0` -> `> 0` | `subprocess.run` gives a negative code only for a signal; git exits 0 or positive here |
| `:134` `check=True` -> `False` | `rev-parse HEAD` runs only after `cat-file -e HEAD:...` succeeded, so HEAD resolves |
| `:225` `is not CATALOG` -> `!= CATALOG` | no other asset equals `CATALOG` (unique source and target) |
| `:292` `== "outdated"` -> `is` | `state` comes from string literals in `asset_state`; CPython interns them |
| `:292` `== "outdated"` -> `<=` | `planned` holds only `SAFE` states; `"unlocked" <= "outdated"` is false |
| `:298` `== "outdated"` -> `is` | as `:292` |
| `:298` `== "outdated"` -> `<=` | as `:292` |
| `:333` `is argparse.SUPPRESS` -> `==` | `SUPPRESS` is a sentinel string; equality and identity agree |
| `:338` `length + indent` -> `\|` | the width comes from `append-jobs`: 11 + 4 = 11 \| 4 = 15 (checked on Python 3.11) |
| `:338` `length + indent` -> `^` | likewise 11 ^ 4 = 15; the shorter verbs never set the maximum |
| `:392` `== "update"` -> `>=` | `copy` and `check` are handled above; `"append-jobs" >= "update"` is false |
| `:406` `__name__ == "__main__"` -> `<=` | an imported module name sorts after `"__main__"` (`"m" > "_"`) |

`:338` is equivalent only for the current verb names: a verb whose invocation length has
bit 2 set and is the longest would make it observable.

## Bash backend, run outside the scanner

BASH_SECTION
