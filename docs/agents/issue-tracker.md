# Issue tracker: GitHub

Issues and specs for this repo live as GitHub issues. For every operation below, use the GitHub MCP tools if the session has them; otherwise `gh` with the command given. GraphQL-backed `gh` porcelain (`gh issue`, `gh pr`) fails in sessions where GitHub's GraphQL endpoint is blocked; `gh api` (REST) works everywhere.

## Conventions

- **Create an issue**: use the GitHub MCP tools if the session has them; otherwise `gh api --method POST repos/{owner}/{repo}/issues -f title="..." -F body=@- < body.md`. `-F body=@-` reads a multi-line body from stdin.
- **Read an issue with its comments and labels**: use the GitHub MCP tools if the session has them; otherwise `gh api repos/{owner}/{repo}/issues/<number> --jq '{number, title, state, body, labels: [.labels[].name]}'` and `gh api repos/{owner}/{repo}/issues/<number>/comments --paginate --jq '.[] | {author: .user.login, body}'` for the comments.
- **List issues**: use the GitHub MCP tools if the session has them; otherwise `gh api --paginate "repos/{owner}/{repo}/issues?state=open&labels=<label>" | jq -s 'add | map(select(.pull_request == null) | {number, title, body, labels: [.labels[].name]})'`. The REST issues endpoint also returns pull requests, hence the filter. It does not embed comments; read an issue when you need them.
- **Comment on an issue**: use the GitHub MCP tools if the session has them; otherwise `gh api --method POST repos/{owner}/{repo}/issues/<number>/comments -F body=@- < comment.md`.
- **Apply / remove labels**: use the GitHub MCP tools if the session has them; otherwise `gh api --method POST repos/{owner}/{repo}/issues/<number>/labels -f "labels[]=<label>"` / `gh api --method DELETE repos/{owner}/{repo}/issues/<number>/labels/<label>`.
- **Close an issue with a comment**: comment first (above), then use the GitHub MCP tools if the session has them; otherwise `gh api --method PATCH repos/{owner}/{repo}/issues/<number> -f state=closed`.

Infer the repo from `git remote -v` and pass owner and repo to the MCP tools; inside a clone, `gh api` fills `{owner}` and `{repo}` in the endpoint.

## Pull requests as a triage surface

**PRs as a request surface: no.** _(Set to `yes` if this repo treats external PRs as feature requests; `/triage` reads this flag.)_

When set to `yes`, PRs run through the same labels and states as issues, with the pull-request equivalents (the GitHub MCP tools if the session has them; otherwise `gh api`):

- **Read a PR with its comments and diff**: use the GitHub MCP tools if the session has them; otherwise `gh api repos/{owner}/{repo}/pulls/<number> --jq '{number, title, state, body, labels: [.labels[].name], author: .user.login}'`, `gh api repos/{owner}/{repo}/issues/<number>/comments --paginate --jq '.[] | {author: .user.login, body}'` for the comments, and `gh api repos/{owner}/{repo}/pulls/<number> -H "Accept: application/vnd.github.diff"` for the diff.
- **List external PRs for triage**: use the GitHub MCP tools if the session has them; otherwise `gh api 'repos/{owner}/{repo}/pulls?state=open' --paginate --jq '.[] | {number, title, body, labels: [.labels[].name], author: .user.login, author_association}'` then keep only `author_association` of `CONTRIBUTOR`, `FIRST_TIME_CONTRIBUTOR`, or `NONE` (drop `OWNER`/`MEMBER`/`COLLABORATOR`).
- **Comment / label / close a PR**: use the GitHub MCP tools if the session has them; otherwise the issue forms under *Conventions* with the PR number (the issues endpoints for comments and labels also take PRs), and `gh api --method PATCH repos/{owner}/{repo}/pulls/<number> -f state=closed` to close.

GitHub shares one number space across issues and PRs, so a bare `#42` may be either — resolve it by reading it as a PR first and as an issue second. Use the GitHub MCP tools if the session has them; otherwise `gh api repos/{owner}/{repo}/issues/42 --jq 'has("pull_request")'`, which answers for both because the issues endpoint also returns PRs.

## When a skill says "publish to the issue tracker"

Create a GitHub issue.

## When a skill says "fetch the relevant ticket"

Read the issue with its comments. Use the GitHub MCP tools if the session has them; otherwise the `gh api` commands under **Read an issue with its comments and labels**.

## Wayfinding operations

Used by `/wayfinder`. The **map** is a single issue with **child** issues as tickets.

- **Map**: a single issue labelled `wayfinder:map`, holding the Notes / Decisions-so-far / Fog body. Create it with that label: use the GitHub MCP tools if the session has them; otherwise `gh api --method POST repos/{owner}/{repo}/issues -f title="<map title>" -f "labels[]=wayfinder:map" -F body=@- < map.md`.
- **Child ticket**: an issue linked to the map as a GitHub sub-issue (`gh api` on the sub-issues endpoint). Where sub-issues aren't enabled, add the child to a task list in the map body and put `Part of #<map>` at the top of the child body. Labels: `wayfinder:<type>` (`research`/`prototype`/`grilling`/`task`). Once claimed, the ticket is assigned to the driving dev.
- **Blocking**: GitHub's **native issue dependencies** — the canonical, UI-visible representation. Add an edge with `gh api --method POST repos/<owner>/<repo>/issues/<child>/dependencies/blocked_by -F issue_id=<blocker-db-id>`, where `<blocker-db-id>` is the blocker's numeric **database id** (`gh api repos/<owner>/<repo>/issues/<n> --jq .id`, _not_ the `#number` or `node_id`). GitHub reports `issue_dependencies_summary.blocked_by` (open blockers only — the live gate). Where dependencies aren't available, fall back to a `Blocked by: #<n>, #<n>` line at the top of the child body. A ticket is unblocked when every blocker is closed.
- **Frontier query**: list the map's open children scoped to the map's sub-issues / task list (use the GitHub MCP tools if the session has them; otherwise `gh api repos/{owner}/{repo}/issues/<map>/sub_issues`), drop any with an open blocker (`issue_dependencies_summary.blocked_by > 0`, or an open issue in the `Blocked by` line) or an assignee; first in map order wins.
- **Claim**: assign the ticket to yourself — the session's first write. Use the GitHub MCP tools if the session has them; otherwise `me=$(gh api user --jq .login)` and `gh api --method POST repos/{owner}/{repo}/issues/<n>/assignees -f "assignees[]=$me"`.
- **Resolve**: comment the answer on the ticket, then close it (use the GitHub MCP tools if the session has them; otherwise the comment and close forms under *Conventions*), then append a context pointer (gist + link) to the map's Decisions-so-far.
