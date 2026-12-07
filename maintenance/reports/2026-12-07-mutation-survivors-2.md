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

Findings 1-5: 20 of the 32 Python survivors are test gaps, grouped in five themes; 12 are
equivalent mutants. Finding 6, a defect in the Bash backend, is at the end, after the Bash
backend run that showed it.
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

Purpose: a data point for #239 box 3, because the scanner left the Bash backend no budget.
In the same unattended session, the backend was called directly, as the scanner calls it, with
the scanner's full budget and the 10 deferred Bash sources in scope order:
`scripts/maintenance-mutation-bash 300 <the 10 files>`, exit 0, 20:48-21:10 UTC. It ran
without a permission prompt or a blocked tool call.

```text
count planned 293
count filtered 0
count assertion 236
count crash 0
count timeout 3
count tool-error 0
count survived 54
```

- planned 293 = 236 killed + 3 timeouts + 54 survived + 0 errors. K > 0.
- Mutated: `scripts/maintenance-baseline.sh` (2 survivors),
  `plugins/repo-maintenance/assets/maintenance-scan.sh` (7),
  `plugins/repo-maintenance/assets/maintenance-scan-mutation.sh` (45) and
  `plugins/repo-maintenance/skills/maintenance-run/references/fix-artipacked.sh` (0).
- Deferred for the budget: the other 6. No `deferred-red` record: no mapped suite was red, in
  the tree or in bashtion's sandbox, so `prek` missing from PATH did not matter this time.
- bashtion 0.2.0, `--jobs $(nproc)`, per-mutant timeout 10x the baseline.

These 54 survivors are **not judged and not filed** in this run: the job's 300-mutant budget
went to Python, and this run was outside the scanner. The three files stay in `## Backlog`,
so the next scanner run judges them. Their mutant keys, for reproduction (bashtion 0.2.0;
apply the mutant in a copy of the tree, then the file's mapped Bats files must fail):

```text
scripts/maintenance-baseline.sh:89 PARAM_REPL 0fde768f08c8aa05
scripts/maintenance-baseline.sh:91 PARAM_DEFAULT 836ad47ffb98599e
plugins/repo-maintenance/assets/maintenance-scan.sh:126 LOOP_CTRL 9e81ca629397ce04
plugins/repo-maintenance/assets/maintenance-scan.sh:148 RETURN_CODE b68f34cd694474ec
plugins/repo-maintenance/assets/maintenance-scan.sh:412 CASE_CTRL 01288aa4c5572207
plugins/repo-maintenance/assets/maintenance-scan.sh:250 LOGICAL_OP fc1a56ff03e0f2ce
plugins/repo-maintenance/assets/maintenance-scan.sh:250 BOOL_CMD af77cae0d40228ef
plugins/repo-maintenance/assets/maintenance-scan.sh:260 LOGICAL_OP 6f364564e376083c
plugins/repo-maintenance/assets/maintenance-scan.sh:260 BOOL_CMD 478ba81969e209c4
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:51 RETURN_CODE 932b873b080dd044
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:84 PARAM_DEFAULT 7537b0ab56e36b10
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:92 LOGICAL_OP 0537e9bc7d8bbd77
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:110 LOGICAL_OP 9a606578a3844720
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:110 LOOP_CTRL 04dcc1460ad17122
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:118 PARAM_DEFAULT 796125e85d0eb47d
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:124 PARAM_DEFAULT d28bdb214808a6e4
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:125 RETURN_CODE 76c7c3b94af25ef0
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:136 RETURN_CODE 7480bcf20e87e1cc
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:140 CASE_CTRL 00d36fbc4cbda84a
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:168 TEST_BIN_OP 9d81cc3027d59136
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:168 RETURN_CODE 94db85b8bbb151ff
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:174 PARAM_DEFAULT 71fbd78d2c43e375
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:175 PARAM_DEFAULT 40e440f3e5827a3d
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:177 PARAM_DEFAULT e630fdc06d2b9df4
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:178 PARAM_DEFAULT ab270a8f274cffc3
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:179 PARAM_DEFAULT ac688bb9d0db1a76
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:189 PARAM_DEFAULT 848f7bbda4df4576
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:204 PARAM_DEFAULT 9037761b2a188faa
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:210 CASE_CTRL 4d7a732176f93500
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:211 CASE_CTRL 56708b9ec8e448d7
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:212 CASE_CTRL c30c169a8e1c2edb
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:207 ARITH_BIN_OP 61d90747382d4a86
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:233 RETURN_CODE efb77a6588809680
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:237 RETURN_CODE 725f619820e36b66
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:240 ARITH_BIN_OP 0c8e0877d285ee52
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:242 RETURN_CODE 681aba4deac72ec0
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:244 ARITH_BIN_OP 368b01720d03a39c
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:246 RETURN_CODE c4c1a58cf20e5179
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:251 PARAM_DEFAULT c9994c18eba50bc2
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:255 PARAM_DEFAULT 51284a1bdecc48fd
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:256 PARAM_DEFAULT 5fc6b97c330f0b2c
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:266 PARAM_DEFAULT adaf32b9a91c6bde
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:288 CASE_CTRL 8daad0f23e981a03
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:269 PARAM_DEFAULT ca1a530aecd836e3
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:270 PARAM_DEFAULT 927655a934997933
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:271 RETURN_CODE 7b2ec328d3385797
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:272 RETURN_CODE 98d7d6c719f7b9b0
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:273 PARAM_REPL c4bdf5e8d3b5a2f5
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:274 RETURN_CODE 5fa9684b0da0417f
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:278 PARAM_DEFAULT 48541772fe596a80
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:279 PARAM_DEFAULT a6ae3c7059eace56
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:280 RETURN_CODE 86907be65ad13502
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:286 RETURN_CODE a5c33636acf12d43
plugins/repo-maintenance/assets/maintenance-scan-mutation.sh:306 PARAM_DEFAULT bad3fe120c5e30e6
```

### 6. The Bash backend's `wait "$!"` never waits for `tee`

- Where: `plugins/repo-maintenance/assets/maintenance-mutation-bash:240`-`:243`
  (`run_bashtion`, added in #291).
- Evidence: each of the 4 bashtion runs printed
  ``scripts/maintenance-mutation-bash: line 243: wait: `': not a pid or valid job spec``.
  bashtion is an external command, so bash sets up `2> >(tee ...)` in the forked child, and
  `$!` in the backend stays empty. Reproduced in isolation on bash 5.2.21:
  `f(){ /bin/false 2> >(cat >&2) || s=$?; echo "[$!]"; wait "$!"; }; f` prints `[]` and the
  same `wait` error; with the builtin `false` instead, `$!` is set.
- Impact: the comment says the `wait` makes sure `tee` has written `bashtion.err` before
  `grep 'baseline test suite failed before mutation testing'` reads it. It does not wait, so
  a source whose suite is red only in the sandbox can race into `bashtion run failed` (exit
  11, Bash `[not checked]`) instead of `deferred-red`. In this run no bashtion call failed, so
  the grep never ran and the outcome was not affected. The stray stderr line is noise in
  every run.
- Proposal: capture bashtion's stderr into the file first and stream it afterwards (or
  start `tee` as a coprocess or explicit background job whose PID is kept), so the read after
  bashtion exits sees the whole file. Add a Bats test where the sandbox baseline is red and
  the backend must print `deferred-red`.
