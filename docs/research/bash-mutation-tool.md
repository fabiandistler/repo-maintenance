# Which Bash mutation tool fits a Bats-tested scanner?

Research for #166 (child of the wayfinder map #165). Checked on 2026-11-19.

## Answer

- **Recommended for the Bash hand run (#169): bashtion v0.1.1.** It is the only candidate built for
  Bash 5 and bats-core. Its mutants come from a real Bash parser. It runs each mutant in a sandbox
  copy, so the working tree is never touched. It has 13 operator categories, including `-z`/`-n`
  and exit codes. A smoke test against the scanner worked on the first try (see "Smoke tests").
- **Fallback: mutate4bash 1.0.0.** It installs and runs, and it is the only candidate that reports
  timeouts, unparsable mutants and `bash -n` failures as separate statuses. Its operator set is
  narrow, though, and a quarter of its mutants on the scanner are junk (redirections read as
  comparisons). It also edits the source file in place.
- **Self-built ast-grep mutator: don't build it for the hand run.** ast-grep finds the mutation
  sites cheaply. Applying, running and classifying the mutants is a driver we would have to
  write and maintain. Only worth it if both tools fail, or if the gate (#170) refuses a young
  single-author dependency.

Caveat that applies to both tools: each one is a few days or months old, has one author, no
stars and no users we can see. Pin by version and checksum, and expect to read their source
when something looks odd.

## Target facts (this repo)

- `scripts/maintenance-scan.sh` is a **symlink** to
  `plugins/repo-maintenance/assets/maintenance-scan.sh` (`ls -la`, origin/main `0bf606c`). The
  tests run the real file: `SCAN="${REPO_ROOT}/plugins/repo-maintenance/assets/maintenance-scan.sh"`
  in `test/scan_helper.bash`. Point every tool at the real path.
- The scanner's tests are split across three files: `test/maintenance-scan.bats` (17 tests),
  `test/maintenance-scan-dependabot.bats` (9) and `test/maintenance-scan-deps-audit.bats` (20)
  (`grep -c @test`). A mutant counts as killed if any of the three suites fails. No single
  suite is enough.
- Baseline: `bats test/maintenance-scan.bats` takes about 2.5 s here; all three suites take
  about 10 s (bashtion's reported baseline time, smoke test 3 below).
- Bash 5.2.21 in this container (`bash --version`).

## Comparison

| | bashtion | mutate4bash | ast-grep (self-built) |
|---|---|---|---|
| Repo | [noissefnoc/bashtion](https://github.com/noissefnoc/bashtion) | [lukasa1993/mutate4bash](https://github.com/lukasa1993/mutate4bash) | [ast-grep/ast-grep](https://github.com/ast-grep/ast-grep) + our driver |
| First / last commit | 2026-11-17 / 2026-11-18 (10 commits) [1] | 2026-08-20 / 2026-08-22 (8 commits) [2] | n/a (tool is mature; driver does not exist) |
| Releases | v0.1.0, v0.1.1, both 2026-11-17, binaries + checksums + SBOM [3] | none, no tags; `pyproject.toml` says 1.0.0 [2][4] | ast-grep-cli 0.51.3 on PyPI (installed today) |
| Stars / forks / open issues | 0 / 0 / 1 (Renovate dashboard) [5] | 0 / 0 / not shown [6] | n/a |
| Authors | 1 | 1 | n/a |
| Self-description | "experimental, personal open-source tool", best-effort maintenance [7] | classifier "Development Status :: 5 - Production/Stable" [4] | n/a |
| Licence | MIT [1] | MIT [2] | MIT (ast-grep) [8] |
| Install footprint | one static Go binary, 4.4 MB (1.9 MB tar.gz); needs `bash` and `bats` [3][7] | Python ≥ 3.11 + `tree-sitter-language-pack==0.13.0`; venv measured at 194 MB [4] | `ast-grep` binary 54 MB (PyPI wheel venv 53 MB) + our driver |
| Parser | `mvdan.cc/sh/v3` (shfmt's parser), `LangBash` [7][9] | tree-sitter-bash via `tree-sitter-language-pack` [10] | tree-sitter-bash; Bash is a built-in language [11] |
| Bash 5 / bats-core | explicit scope: Bash 5.x + bats-core 1.10+ [7] | Bash via tree-sitter; `.bats` files treated as tests, not mutated; no bats integration beyond running a command [10] | whatever the driver does |
| Mutants on the scanner | 119 [S1] | 57 (plus 57 duplicates via the symlink) [S2] | 62 sites from 6 rules [S4] |
| How it runs one file | `--target <file> --test <file.bats>`; one primary `.bats` per target [7] | positional path filter + `--test-command "<any shell cmd>"` [12] | driver's job |
| Where mutants run | per-worker sandbox copy of the workspace; source untouched [7][13] | **in place** in the working tree, restored after each mutant, with a crash-recovery journal at `target/mutation/active.json` [10] | driver's job |
| Parallel | yes, `--jobs` (default: CPU count) [7] | no, sequential [10] | driver's job |
| Separates killed / timeout / syntax error | killed, survived, timeout, error are separate statuses; **timeouts count as killed in the score** [7][13]; unparsable mutants are dropped at generation and never run [9] | killed, survived, timeout, `invalid` (tree-sitter parse error), `compile-error` (`bash -n` fails) are all separate [10]; any timeout or invalid mutant makes the run exit 1 [12] | driver's job (`bash -n`, `timeout` exit 124) |
| Gate features | `--min-score`, `--git-diff <ref>`, `--format json/markdown/llm`, pragmas `# bashtion: disable…` [7] | exit 2 on survivors, `--json` manifest [12] | driver's job |

Sources are listed at the end. [S1]–[S4] are the smoke tests below.

## Operators

**bashtion** [7], 13 categories, all switchable with `--disable-category`:
`LOGICAL_OP` (`&&`↔`||`), `PIPELINE_NEG` (`! cmd`↔`cmd`), `TEST_BIN_OP` (`==`/`=`↔`!=`, `=~`
negated, `-eq`↔`-ne`, `-lt`/`-le`/`-gt`/`-ge` boundary swaps), `TEST_UNARY_OP` (`-z`↔`-n`;
`-e -f -d -s -r -w -x -L` → negated), `ARITH_BIN_OP`, `ARITH_CMP_OP`, `RETURN_CODE`
(`return 0`↔`return 1`, `exit 0`↔`exit 1`), `BOOL_CMD` (`true`↔`false`), `PARAM_DEFAULT`
(`:-`↔`:+`, `#`↔`##`, `%`↔`%%`), `PARAM_REPL`, `PARAM_SLICE`, `LOOP_CTRL`
(`break`↔`continue`), `CASE_CTRL` (`;;`↔`;&`).
On the scanner: 41 LOGICAL_OP, 24 TEST_UNARY_OP, 19 PIPELINE_NEG, 14 TEST_BIN_OP,
10 RETURN_CODE, 5 CASE_CTRL, 2 BOOL_CMD, 2 PARAM_DEFAULT, 1 ARITH_BIN_OP, 1 LOOP_CTRL [S1].

**mutate4bash** [10]: a token swap table, applied to any leaf node outside comments, strings,
words and heredocs: `==`↔`!=`, `>`→`<=`, `<`→`>=`, `>=`→`<`, `<=`→`>`, `&&`↔`||`,
`true`↔`false`, `-eq`↔`-ne`, `-gt`→`-le`, `-ge`→`-lt`, `-lt`→`-ge`, `-le`→`-gt`, and `+ - * /`
inside binary expressions. **No `-z`/`-n`, no exit codes, no `!` negation, no parameter
expansions.** On the scanner: 42 `||`, 38 `&&`, 14 `>`, 6 `-gt`, 4 `true`, 2 each of `==`, `<`,
`-ge`, `-eq`, `+` (counted over both paths, so halve them) [S2].

The code is generated from a multi-language template: `core.py` carries replacement tables for
TypeScript, Python, Rust, Swift, ObjC, C and C++ and selects `bash`, and `cli.py` contains
`if 'bash' in {"c", "cpp", "objc"}` [10][12]. The commit log says "Refresh mutate4bash from the
reviewed generator" [2].

## Smoke tests

All runs used the worktree at origin/main `0bf606c`, after `git submodule update --init`, with
bats from `test/bats/bats-core/bin/bats`. `git status` was clean after every run.

**[S1] bashtion `--list`.** Downloaded `bashtion_0.1.1_linux_amd64.tar.gz` from the v0.1.1
release; its SHA-256 `36397bd2…a26046` matches `checksums.txt`. `bashtion --version` →
`bashtion version 0.1.1`. `--list` on the real scanner path: 119 mutants, exit 0.

**[S3] bashtion run, `RETURN_CODE` only (10 mutants)**, all other categories disabled:

1. `--test test/maintenance-scan.bats`: 2 killed, 8 survived, all 8 marked `UNCOVERED`
   (baseline coverage found those lines never ran, so the mutant was never run). 3.1 s.
2. The same with `--no-coverage`: the same 2 killed, 8 survived. So coverage skipping did not
   hide any kills here.
3. `--test test/maintenance-scan-dependabot.bats`: 5 killed, 5 survived (2 uncovered).
4. `--test test/maintenance-scan.bats --bats-args "test/maintenance-scan-dependabot.bats
   test/maintenance-scan-deps-audit.bats"`: **8 killed, 2 survived** (lines 146 and 153, the
   Dependabot gh-error and empty-runs branches). 26 s with 4 workers, baseline 10 s.

Run 4 is the way to use all three suites in one run. bashtion puts `--bats-args` in front of the
test file on the bats command line [13], and bats accepts several files. **This use of
`--bats-args` is not documented.** It worked here, but treat it as a workaround. The documented
alternative is one run per suite, then merging survivors by mutant ID (IDs were the same across
runs). With `--format json` the report only lists survivors (`survived_mutants`), plus the counts.
That is enough to compute "killed by any suite".

Run log note: bashtion warns that the sandbox skipped `.claude-plugin`, `.github` and
`.out-of-scope`. All three suites still passed their baseline. `--workspace-include` adds them
back if a future test needs them [7].

**[S2] mutate4bash `--list`.** Installed from the git checkout into a venv with `uv pip install`
(194 MB). `--list maintenance-scan.sh` → 114 sites: the same 57 twice, once per path. The tool
walks `scripts/maintenance-scan.sh` (the symlink) as its own file.

**mutate4bash run, 6 mutants**: `mutate4bash plugins/repo-maintenance/assets/maintenance-scan.sh
--test-command "test/bats/bats-core/bin/bats test/maintenance-scan.bats" --max-mutants 6`
→ 3 killed, 3 survived, exit 2, 20 s. The source was restored and `git status` stayed clean.
Only the first suite was in the test command, so the survivors say nothing about the scanner.

**[S4] ast-grep.** `ast-grep` 0.51.3 from PyPI. Six YAML rules (about 35 lines) found 62 sites
in the scanner: 21 `||` lists, 20 `&&` lists, 10 `return/exit 0|1`, 5 `-eq…-ge`, 3 `-z/-n`,
3 string comparisons. `ast-grep scan --rule rules.yml --json=compact` gives the byte range of
each site.

## Defects and risks found

**mutate4bash**

- **Redirections are mutated as comparisons.** 14 of its 57 sites are `>` in `>/dev/null`, so the
  mutant is `<=/dev/null`. `$(<package.json)` on line 98 becomes `$(>=package.json)`. The cause:
  `>` and `<` are in the common swap table, and the check only skips nodes inside comments,
  strings and words [10]. Such mutants are mostly noise. They are likely "killed" by an unrelated
  failure, which inflates the score.
- **The symlink.** Without a path filter, every site is mutated twice. Worse, reading the code:
  mutating through the symlink path calls `os.replace()` on the symlink, which replaces the link
  with a regular file [10]. The restore writes the original bytes the same way. So a run that
  includes `scripts/maintenance-scan.sh` should leave a regular file where the symlink was
  (inferred from the code, not tested). Always filter on the real path.
- The default test command is hard-coded to `bats tests` [10], which does not exist here.
  `--test-command` is required.
- Each `invalid` or `timeout` mutant makes the whole run exit 1 ("infrastructure failure")
  [12]. `--allow-compile-errors` only covers `compile-error`.
- No releases, no tags, nothing on PyPI that we found. Install is `pipx install git+…` [2].

**bashtion**

- Two days old, v0.1.1, one author, 0 stars [1][3][5]. The README calls it experimental with
  best-effort maintenance [7].
- Timeouts are reported separately but **count as killed** in the mutation score
  (`(Killed + Timeout) / (Total - Errors)`) [13]. For a fair score, read the `timeout` count
  next to the score.
- Syntax-invalid mutants are never reported. The generator re-parses each mutant (enclosing
  function, then the whole file) and silently drops the ones that fail [9]. That is safe, but
  you cannot see how many were dropped.
- "1-to-1 target-to-suite pairing" is a documented limit [7]. See the `--bats-args` workaround
  above.
- Test filtering (`bats --filter` per mutant, from coverage and a static call graph) could cause
  false survivors. The runner re-runs every survivor without the filter before reporting it [13].
- An incremental cache lives in `${XDG_CACHE_HOME:-~/.cache}/bashtion/`. The README says to pass
  `--no-cache` for authoritative runs [7].

**ast-grep (self-built)**

- Finding sites is the cheap part. A `&&`/`||` swap has to rewrite the whole `list` node
  (`pattern: $A && $B` with `fix: $A || $B`), because the operator is an anonymous token. That
  works, but nested lists overlap.
- The driver still has to: apply one site at a time by byte offset, swap one operator for
  several targets (`-gt` → `-ge` and `-le`), run `bash -n`, run the three suites under
  `timeout`, sort exit 124 / `bash -n` failure / non-zero / zero into the four classes, restore
  the file, and write a report. My estimate is 80 to 120 lines of Bash or Python plus tests, so
  about half a day. That estimate is unverified: I did not write the driver.
- The only gain over bashtion is control over the operators and the classes, and no
  third-party mutator to trust.

## For the follow-up tickets

- **#169 (Bash hand run):** use
  `bashtion --target plugins/repo-maintenance/assets/maintenance-scan.sh --test test/maintenance-scan.bats --bats-args "test/maintenance-scan-dependabot.bats test/maintenance-scan-deps-audit.bats" --bats test/bats/bats-core/bin/bats --no-cache --format json`
  (or `--format text` to read it). Expect 119 mutants and a few minutes with 4 workers. That is
  extrapolated from S3 (10 mutants in 26 s), not measured. Do not target `scripts/maintenance-scan.sh`.
- **#170 (gate hand run):** bashtion already has `--min-score` and `--git-diff origin/main`. Pin
  the release by version and SHA-256, because the project is two days old. Remember that
  timeouts count as kills in `--min-score`.

## What I could not verify

- Whether anyone else uses either tool. GitHub shows 0 stars and no "Used by" for both [5][6].
  I found no other mention of them.
- mutate4bash's open issue count (the GitHub page showed none) and whether it is on PyPI.
- bashtion's full run time on all 119 mutants, and how it behaves when a mutant hangs. No
  timeout happened in the smoke tests.
- The symlink-breaking behaviour of mutate4bash. It is read from the code, not observed.
- ast-grep's docs site (`ast-grep.github.io`) was not reachable from this session. The Bash
  language row and the `--json` flags come from the docs' source repo
  ([ast-grep/ast-grep.github.io](https://github.com/ast-grep/ast-grep.github.io)) instead.

## Sources

1. bashtion git history and `LICENSE`, HEAD `4e4d874`: https://github.com/noissefnoc/bashtion/commits/main
2. mutate4bash git history and `LICENSE`, HEAD `01cb2d8`: https://github.com/lukasa1993/mutate4bash/commits/main
3. bashtion releases page and `checksums.txt` of v0.1.1: https://github.com/noissefnoc/bashtion/releases
4. mutate4bash `pyproject.toml`: https://github.com/lukasa1993/mutate4bash/blob/01cb2d872edadc72c3ff9a7bd8405fe099b49953/pyproject.toml
5. bashtion repo and issues pages (stars, forks, issue #4): https://github.com/noissefnoc/bashtion, https://github.com/noissefnoc/bashtion/issues
6. mutate4bash repo page: https://github.com/lukasa1993/mutate4bash
7. bashtion README: https://github.com/noissefnoc/bashtion/blob/4e4d8742869e0ca61826ccfce4423604e006aee8/README.md
8. ast-grep-cli 0.51.3 wheel metadata and `LICENSE` (MIT, © 2022 Herrington Darkholme): https://pypi.org/project/ast-grep-cli/
9. bashtion `internal/mutator/mutator.go` (parser, scoped syntax check): https://github.com/noissefnoc/bashtion/blob/4e4d8742869e0ca61826ccfce4423604e006aee8/internal/mutator/mutator.go
10. mutate4bash `src/mutate4bash/core.py`: https://github.com/lukasa1993/mutate4bash/blob/01cb2d872edadc72c3ff9a7bd8405fe099b49953/src/mutate4bash/core.py
11. ast-grep language list: https://github.com/ast-grep/ast-grep.github.io/blob/main/website/reference/languages.md
12. mutate4bash `src/mutate4bash/cli.py`: https://github.com/lukasa1993/mutate4bash/blob/01cb2d872edadc72c3ff9a7bd8405fe099b49953/src/mutate4bash/cli.py
13. bashtion `internal/runner/runner.go` (statuses, `Score()`, `classifyMutantOutcome`, unfiltered re-run of survivors): https://github.com/noissefnoc/bashtion/blob/4e4d8742869e0ca61826ccfce4423604e006aee8/internal/runner/runner.go
