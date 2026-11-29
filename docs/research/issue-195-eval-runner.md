# Can the maintenance-run eval run on a GitHub Actions runner?

Measurement for [#195](https://github.com/fabiandistler/repo-maintenance/issues/195) on wayfinder map [#165](https://github.com/fabiandistler/repo-maintenance/issues/165). Branch `research/issue-195-eval-runner` (throwaway, not for merge). Date: 2026-11-29.

## Question

Run one full `maintenance-run` eval case on a GitHub Actions runner and record:

- the Claude Code version;
- whether the workspace accepts writes;
- how far the case gets before it needs GitHub;
- cost and wall time of one full run;
- runs that ended on an API error, counted apart from kills.

Background is in `docs/research/skill-mutation-oracle.md` (branch `research/skill-mutation-oracle`): `claude plugin eval` is the cheapest oracle, but in the root container its Bash sandbox could not write.

## Setup

- `claude plugin eval` 2.1.326, model `claude-opus-5-5`, one run per case, no ablation, `--allow-tools Bash Write Edit --keep-temp`.
- Cases on the branch:
  - `full-run-reaches-github`: fixture repo with `MAINTENANCE.md` and a clean tree; its origin is a local bare repo, so no network and no GitHub.
  - `sandbox-write-probe`: `touch probe.txt && mkdir -p probe-dir && printf 'ok\n' > probe-dir/file.txt && cat ...`.
- Workflow `.github/workflows/eval-runner-probe.yml`; traces uploaded as the `eval-results` artifact.
- Two non-root GitHub-hosted runners, both `runner` uid 1001:
  - `ubuntu-latest`, Ubuntu 26.04 image 20261122.9, kernel 7.0.0-1020-azure.
  - `ubuntu-22.04`, image 20261122.372, kernel 6.8.0-1073-azure.

## Results

| runner | sandbox start | workspace write | full case | probe | API errors |
| --- | --- | --- | --- | --- | --- |
| ubuntu-latest (26.04) | fails | no command runs | 6 turns, 24 s, $0.1819 | 2 turns, 13 s, $0.0939 | none |
| ubuntu-22.04 (6.8) | starts | read-only | 4 turns, 17 s, $0.1615 | 2 turns, 12 s, $0.0927 | none |

All runs: `partial: false`, `error: null`; no run ended on an API error. Costs are one attempt to the stop point, not a complete case.

### ubuntu-latest: the sandbox does not start

Every Bash call fails before the command runs:

```
apply-seccomp: write /proc/self/setgroups (nested userns is capability-restricted; caller must provide CAP_SYS_ADMIN): Permission denied
```

The `maintenance-run` skill still fires (grader `skill-fired` passes) and the agent calls the sync script, but the call fails; it then reads the fixture with `Glob` and stops. The probe's `touch` never runs.

A mitigation was tried: `sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0` (it was 1), `kernel.unprivileged_userns_clone=1`; a direct `bwrap --unshare-user --dev-bind / / true` then printed `bwrap: ok`. The eval's sandbox still failed with the same error, so the failure is its nested user namespace, not the AppArmor setting alone.

### ubuntu-22.04: the sandbox starts, the workspace is read-only

The probe command runs and fails on its first write:

```
touch: cannot touch 'probe.txt': Read-only file system
```

The full case's sync script runs and fails at `git fetch`:

```
error: cannot open '.git/FETCH_HEAD': Read-only file system
git fetch origin failed.
exit 6
```

This reproduces the root container's `Read-only file system` exactly. The agent stops at precondition 1 and reports that nothing was changed. The run never reaches the GitHub check (precondition 5) and no job runs.

## How far the full case gets

- Skill fires, sync script runs, `git fetch` fails: the case stops at precondition 1.
- Graders: `skill-fired` passes, `sync-ran` passes (Bash was called), `github-check-reached` and `abort-line` fail.
- No branch, commit, run record or PR. The case does not need GitHub; it needs a writable workspace.
- A complete run, up to the GitHub check, was not observed on either runner.

## Answer

A GitHub-hosted runner does not give the eval a writable workspace. On 26.04 the sandbox cannot start; on 22.04 it starts but mounts the workspace read-only. The docs' "workspace writable" claim does not hold under the Bash sandbox on either runner.

So the runner setup is a dead end for the `maintenance-run` eval suite as built: `claude plugin eval` with Bash grants cannot run the cases there. [#197](https://github.com/fabiandistler/repo-maintenance/issues/197) must choose a different environment or harness, or change the eval sandbox; this measurement closes the "run it on a GitHub runner" option.

## Artifacts

- Runs: [46259286054](https://github.com/fabiandistler/repo-maintenance/actions/runs/46259286054) (ubuntu-latest, first), [46259689561](https://github.com/fabiandistler/repo-maintenance/actions/runs/46259689561) (ubuntu-latest, traces), [46260029459](https://github.com/fabiandistler/repo-maintenance/actions/runs/46260029459) (ubuntu-latest, sysctl preflight), [46260451812](https://github.com/fabiandistler/repo-maintenance/actions/runs/46260451812) (ubuntu-22.04).
- Workflow: `.github/workflows/eval-runner-probe.yml`.
- Cases: `plugins/repo-maintenance/evals/full-run-reaches-github/`, `plugins/repo-maintenance/evals/sandbox-write-probe/`.
- Traces and `results-*.json` are in each run's `eval-results` artifact.
