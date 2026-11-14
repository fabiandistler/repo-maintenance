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

`.github/workflows/triage-label.yml` adds `needs-triage` to every new issue that opens without a state label. It is a thin caller of the software factory in [fabiandistler/agents](https://github.com/fabiandistler/agents) (#153), like the two workflows below; their behavior is documented there, in [`docs/agents/triage-labels.md`](https://github.com/fabiandistler/agents/blob/main/docs/agents/triage-labels.md).

## Automated triage

`.github/workflows/issue-triage.yml` triages issues by people with write access: a new one filed without a state label or with `needs-triage`, and one the maintainer labels `needs-triage` again. It posts one comment with a category, a recommended state, and questions or a draft agent brief. The bot sets only `needs-info`; every other state is the maintainer's. Details: [Automated triage](https://github.com/fabiandistler/agents/blob/main/docs/agents/triage-labels.md#automated-triage).

Unlike in agents, a reporter's reply to a `needs-info` issue is not re-triaged until a person re-adds `needs-triage`: the caller has no `issue_comment` trigger (see the comment in `issue-triage.yml`).

## Implementer claim

Adding `ready-for-agent` to an open issue starts `.github/workflows/implementer.yml`. Its first write claims branch `agent/issue-<n>`; a ticket with an open blocker, without a contract by a person with write access, or arriving while another implementer run works loses `ready-for-agent` and gets a comment saying why. A run whose checks stay red, or that finds a branch with commits and no PR, sets `ready-for-human`; a contract it cannot read gets `needs-info`. Details: [Implementer claim](https://github.com/fabiandistler/agents/blob/main/docs/agents/triage-labels.md#implementer-claim).
