# Triage Labels

The skills speak in terms of five canonical triage roles. This file maps those roles to the actual label strings used in this repo's issue tracker.

| Label in mattpocock/skills | Label in our tracker | Meaning                                  |
| -------------------------- | -------------------- | ---------------------------------------- |
| `needs-triage`             | `needs-triage`       | Maintainer needs to evaluate this issue  |
| `needs-info`               | `needs-info`         | Waiting on reporter for more information |
| `ready-for-agent`          | `ready-for-agent`    | Fully specified, ready for an AFK agent  |
| `ready-for-human`          | `ready-for-human`    | Requires human implementation            |
| `wontfix`                  | `wontfix`            | Will not be actioned                     |

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the corresponding label string from this table.

`.github/workflows/triage-label.yml` adds `needs-triage` to every new issue that opens without a state label. It is a thin caller of the software factory in [fabiandistler/agents](https://github.com/fabiandistler/agents) (#153), like the workflows below; their behavior is documented there, starting from [`docs/agents/triage-labels.md`](https://github.com/fabiandistler/agents/blob/main/docs/agents/triage-labels.md).

## Automated triage

`.github/workflows/issue-triage.yml` triages issues by people with write access: a new one filed without a state label or with `needs-triage`, and one the maintainer labels `needs-triage` again. It posts one comment with a category, a recommended state, and questions or a draft agent brief. The bot sets `needs-info` or `ready-for-human`; `ready-for-agent` and `wontfix` are the maintainer's. If the repository variable `TRIAGE_READY_FOR_AGENT_DAILY_CAP` is a positive integer N, the bot also replaces `needs-triage` with `ready-for-agent` on a complete triage that recommends it, at most N times in 24 hours ([ADR-0039](https://github.com/fabiandistler/agents/blob/main/docs/adr/0039-triage-sets-ready-for-agent.md)). A label the bot sets starts no `labeled` run, so the triage then dispatches the implementer queue; after a failed dispatch the queue's hourly run starts the issue. Details: [Automated triage](https://github.com/fabiandistler/agents/blob/main/docs/agents/triage-labels.md#automated-triage).

Unlike in agents, a reporter's reply to a `needs-info` issue is not re-triaged until a person re-adds `needs-triage`: the caller has no `issue_comment` trigger (see the comment in `issue-triage.yml`).

## Implementer claim and queue

A person adding `ready-for-agent` to an open issue starts `.github/workflows/implementer.yml`; a label the triage bot sets (see [Automated triage](#automated-triage)) waits for the queue. Its first write claims branch `agent/issue-<n>`. A ticket without a contract by a person with write access loses `ready-for-agent`; one with an open blocker, or arriving while another implementer run works, keeps the label and waits. Each gets a comment saying why. A run whose checks stay red, or that finds a branch with commits and no PR, sets `ready-for-human`; a contract it cannot read gets `needs-info`. Details: [Implementer claim](https://github.com/fabiandistler/agents/blob/main/docs/agents/implementer-queue.md#implementer-claim).

`.github/workflows/implementer-queue.yml` starts the waiting issues, those the triage bot labelled included, lowest number first, each once no implementer run works and its blockers are closed as completed. It runs after an implementer run completes, after the triage bot sets `ready-for-agent`, when an issue closes, hourly, once when a push to `main` changes the queue file (its merge or a pin bump), and by hand (a dry run unless its `dry_run` box is cleared). The hourly run is a slow fallback: GitHub starts scheduled runs late or skips them. Re-adding the label to an issue that still carries it starts nothing; to take an issue out of the queue, remove `ready-for-agent`. Details: [Implementer queue](https://github.com/fabiandistler/agents/blob/main/docs/agents/implementer-queue.md#implementer-queue).

## Retro, issue links, hand-applied follow-ups and review retry

`.github/workflows/retro.yml` runs daily and, once ten agent PRs (`agent/issue-<n>`) have merged since the last retro, looks at the one with the most non-pass review rounds. It opens at most one PR from `agent/retro-<n>` that changes only `instructions/`, `docs/agents/` or `AGENTS.md`; the PR goes through the normal review and your merge. The commit that added the file is its floor: PRs merged earlier are never counted. Repository variables `RETRO_EVERY` and `RETRO_MODEL` are optional. Details: [Retro](https://github.com/fabiandistler/agents/blob/main/docs/agents/retro.md).

`.github/workflows/pr-issue-links.yml` fails a PR whose body names no issue with a closing keyword, does not say `Part of #n` and does not say `No issue: <reason>`. Dependabot and `maintenance/` PRs are skipped. It is not a required check here.

`.github/workflows/hand-part-follow-up.yml` files one `ready-for-human` issue for each top-level `##` section ending in "to add by hand" of a merged implementer PR, because a run cannot write `.github/workflows/`, `.claude/` or `.pre-commit-config.yaml`.

`.github/workflows/review-retry.yml` re-runs, once per head, a review that the usage limit left `review:unavailable`, after the limit's reset, by dispatching `pr-review.yml`. It runs after each `pr-review` run and hourly, and a reset due within 5h40m gets a waiter that sweeps then; a manual run is a dry run unless its `dry_run` box is cleared. It is model-free, but each retry is one more review run. Details: [ADR-0029](https://github.com/fabiandistler/agents/blob/main/docs/adr/0029-review-retry-after-usage-limit.md).

## Conflict merge hand-offs

`.github/workflows/conflict-merge.yml` writes its plan to the run summary on pushes to `main`. When a manual fix hands a conflict back to a person, it comments on the pull request and adds `needs-review`. For an `agent/issue-<n>` branch it also moves the linked issue from `ready-for-agent` to `ready-for-human`. The [repository's factory notes](../../AGENTS.md#software-factory) describe how to review a fix pushed to a `maintenance/` branch. [Conflict merge runbook](https://github.com/fabiandistler/agents/blob/921a699442b4a946a364f6f6fee3152526761b3d/docs/agents/conflict-merge.md)
