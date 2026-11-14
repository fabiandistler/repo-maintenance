# Bootstrap in an R package

Two bootstrap steps apply only to an R package (the repo has a `DESCRIPTION`). Do both
before opening the bootstrap PR (SKILL.md, *Bootstrap*).

## Pre-existing r-lint findings

The r-lint gate runs bare `lintr::lint_package()` and reads the repo's committed `.lintr`
as the lint scope; the hook setup script (`setup-hooks.sh`, the bootstrap's git hooks step)
wrote the default - object_usage + unused_import, brace_linter off - only when the repo had
none. Run the same command before opening the PR and list pre-existing findings in the PR
description:

```bash
Rscript -e 'l <- lintr::lint_package(); print(l); if (length(l)) quit(status = 1)'
```

Scope a finding out in `.lintr` only when it is a false positive: an `exclusions: list()`
entry (per file name as a list element, reason named as an R comment inside the list), never
a code fix in the bootstrap PR. When the local machine has no R or no lintr, say so in the
PR description instead of skipping the check silently - the gate runs with a fresh R and
`extra-packages: any::lintr, local::.`.

## `.Rbuildignore` for the bootstrap's own files

One guard against the bootstrap itself: `R CMD build` now ships the top-level files the
bootstrap created (`MAINTENANCE.md`, `scripts/`, `maintenance/`), and the NOTE `R CMD check`
then reports makes the post-run check (SKILL.md step 4) differ from the recorded baseline.
Add the usethis-style anchored lines `^MAINTENANCE\.md$`, `^scripts$`, `^maintenance$` - and
`^\.lintr$` when a `.lintr` now exists in the repo - to `.Rbuildignore`, each only when that
exact line is not already there.
