# Collecting note metadata (`collect`)

> When to read: Step 4, when the plain `collect` run is not enough (several topics in one change set, offline, a range it cannot tell, a PR to attach).

| Situation | Input |
|---|---|
| Issue branch | nothing (base = merge-base with the development branch) |
| Shared branch, commits link the issue URL | `--issue N` |
| Change set since the last note (session-end, merge) | nothing in those modes, or `--change-set` |
| Change set mixing topics | read `commit_outline`, then one `--commits a,b,c` run per topic |
| Anything else | `--base` (commit before the first one) and `--head` |

With a brain destination (or `--shape issue-record`) it also fetches the issue, comments (`is_report` marks the
pro-report comment) and PR with your PAT (`--no-github` offline; `github.fetched: false` > read them with `pro-github`).

`range_unknown` means it could not tell the commits apart: pass `--base`/`--head` or `--commits`. Pass `--capture-mode manual`
when the user asked directly outside the repo's mode. Get the PR with `pro-github list-prs` first when one exists.

The response has `frontmatter` (flat lines to append as is), `metadata`, and `suggested`: `id`, `file_name`, `note_dir`,
`topic_hints`, `existing_topics` (reuse these tags) and `related` notes (link the ones that really relate).
