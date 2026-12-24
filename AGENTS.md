## Checks

Run the checks before every push: [README *Run the checks*](README.md#run-the-checks).
Before merging a change to `plugins/repo-maintenance/skills/maintenance-run/SKILL.md`, run its hand-run content eval: [`docs/evals/maintenance-run/`](docs/evals/maintenance-run/README.md).
The PR review fails a PR on the rules in [`instructions/review-standards.md`](instructions/review-standards.md), *Rules*; read them before you change a shipped asset.

## Agent skills

### Issue tracker

Issues live as GitHub issues (via the GitHub MCP tools, or the `gh` CLI where the session has none). See `docs/agents/issue-tracker.md`.

### Triage labels

Default five canonical roles, each label string equal to its name. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Software factory

`triage-label.yml`, `issue-triage.yml`, `pr-review.yml`, `implementer.yml`, `implementer-queue.yml`, `rework.yml`, `fix-task.yml`, `retro.yml`, `pr-issue-links.yml`, `hand-part-follow-up.yml`, `review-retry.yml`, `conflict-merge.yml` and `caller-check.yml` in `.github/workflows/` call the factory in fabiandistler/agents.
All callers pin the same commit on agents `main`. Dependabot opens one pull request that bumps them (group `agents` in `.github/dependabot.yml`). If the new commit needs a wider permission in a caller ([known cases](https://github.com/fabiandistler/agents/blob/main/docs/agents/factory-onboarding.md#one-sha-for-all-callers)), add it by hand in that pull request, or GitHub refuses the run; `caller-check.yml` names it. `tests/test_factory_callers.py` enforces the shared pin.
A person adding `ready-for-agent` to an issue starts the implementer; an issue that has to wait, or that the triage bot labelled, keeps the label, and `implementer-queue.yml` starts it later. The rules are in `docs/agents/triage-labels.md`.
`pr-review.yml` skips `maintenance/` branches, which `maintenance-pr-review.yml` reviews.
`report-auto-merge.yml` merges a `maintenance/` PR that only adds a report and its run record, once that review passed and every other check is green. Every other `maintenance/` PR waits for the maintainer.
After a `concerns` or `block` review of an `agent/<name>` PR, `rework.yml` fixes the findings; `fix-task.yml` files failed factory runs as `factory-failure` issues.
`conflict-merge.yml` plans on pushes to `main`. A manual run with `dry_run` off can resolve conflicts and run the implementer's checks. Review any resolution pushed to a `maintenance/` branch before merging because the push starts no automated review.
`review-retry.yml` re-runs, once per head, a review that the usage limit left `review:unavailable`, after the limit's reset; it dispatches `pr-review.yml` with its `pr` and `dry_run` inputs.
`retro.yml` proposes a change to `instructions/`, `docs/agents/` or `AGENTS.md` after every ten merged agent PRs (`agent/retro-<n>`). `pr-issue-links.yml` fails a PR body that names no issue, does not say `Part of #n` and does not say `No issue:`; Dependabot and `maintenance/` PRs are skipped. `hand-part-follow-up.yml` files a `ready-for-human` issue for each "to add by hand" section of a merged agent PR.
