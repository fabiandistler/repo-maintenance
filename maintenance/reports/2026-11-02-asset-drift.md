# asset-drift - 2026-11-02

Job: `asset-drift` (first run, score infinite, cooldown 30d). Baseline before: green, 8/8.
Started from `main` at `756a62d69c3b23c5687d404850a68043268f8d8b`.

## Scanner output

`python3 plugins/repo-maintenance/assets/maintenance-assets.py check --ci github` (exit 0):

```
lock      maintenance/assets.lock: missing, no copy is locked
symlink   scripts/maintenance-scan.sh <- assets/maintenance-scan.sh: symlink, not a copy: skipped
unknown   .github/workflows/maintenance-gate.yml <- assets/ci/github-maintenance-gate.yml: differs from the plugin, no lock row: report
catalog   MAINTENANCE.md states the template's jobs as the template does
summary   0 for `update` or `append-jobs`, 1 to report
```

Nothing to `update` or `append-jobs`, as MAINTENANCE.md predicted for this repo (no lock;
scanner is a symlink; gate is adapted). The catalog matches `assets/MAINTENANCE.template.md`:
no `missing-job`, `changed-job` or `changed-question`.

## Finding 1 - `.github/workflows/maintenance-gate.yml` is `unknown` (adapted on purpose)

Diff against the plugin (`diff -u plugins/repo-maintenance/assets/ci/github-maintenance-gate.yml .github/workflows/maintenance-gate.yml`), summarized:

- Header comment replaced by one that names the deliberate omissions and the added job.
- `push.branches: [main, master]` -> `[main]`.
- Jobs `workflow-security` (zizmor), `python-lint` (ruff, bandit) and `r-lint` (lintr) removed.
- Job `secrets` (gitleaks): **byte-identical** to the plugin's job, pins included.
- Job `baseline` added: checkout with `submodules: true`, `pipx install uv==0.13.0`,
  `scripts/maintenance-baseline.sh` (#33, #73).

Check of each stated reason against the repo today:

| Omission | Stated reason | Holds? |
|---|---|---|
| `python-lint` | gated on `pyproject.toml` / `requirements.txt`, which the repo lacks | yes - neither file exists at the root; ruff runs in the baseline instead |
| `r-lint` | gated on `DESCRIPTION`, which the repo lacks | yes - no `DESCRIPTION` |
| `workflow-security` | "this file is the repo's only workflow" | still the only workflow (`.github/workflows/` has just this file). See finding 2 |

**Recommendation: keep the adaptation.** Taking the plugin's version would add two jobs that
never run and drop the `baseline` job, which is the repo's real test gate. Nothing for the
plugin to learn: the template's `hashFiles` guards already handle a repo without packages; this
repo only removed jobs that would be permanently skipped. Consequence: the gate stays
`unknown` on every `asset-drift` run, which the catalog already documents (#91 tracks
recognizing older copies; it would not change this one, which is a deliberate edit).

## Finding 2 - the repo's own workflow is not audited by zizmor in CI

The omission reason "this file is the repo's only workflow" says why the job was dropped, not
why the only workflow needs no audit. The baseline runs zizmor only over the shipped gates:

```
scripts/maintenance-baseline.sh:104: ... zizmor@$ZIZMOR --offline ... "$A"/ci/github-*.yml
```

So `.github/workflows/maintenance-gate.yml` - whose pins Dependabot moves - gets no
`unpinned-uses`, `artipacked` or `excessive-permissions` check on a PR. Locally it is clean
today: `uvx zizmor@1.30.1 --offline --persona=regular --min-severity=medium .github/workflows/`
-> "No findings to report" (4 suppressed).

Proposal: add `.github/workflows/` to the baseline's zizmor call (one path argument), or
restore the template's `workflow-security` job. Either changes a gate, so it is not part of
this PR.

## Not covered

- `scripts/maintenance-scan.sh` is a symlink: by design always current, skipped.
- No `maintenance/assets.lock`: by design for this repo (MAINTENANCE.md), not created.

## Outside this job (for `deps-audit`, not filed here)

The baseline pins zizmor `1.30.1` (`scripts/maintenance-baseline.sh`) while the shipped gate
pins `version: 1.31.1` (`assets/ci/github-maintenance-gate.yml`), so the baseline audits the
shipped gates with an older zizmor than the one they run in target repos.
