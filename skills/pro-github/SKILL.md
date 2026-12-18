---
name: pro-github
description: "All GitHub work: create, read, edit, close issues and PRs, comments, labels, assignees, merges, repo exploration, Actions logs and secrets. Use for any GitHub issue, PR, label, comment, Actions or secret task, before other skills."
---

# GitHub Mode

## When to use

This is a standalone GitHub control skill. It does all issue/PR/repo/Actions/secret work without other skills.
Other skills (pro-report, pro-changelog-deploy and so on) also call this script.

Talk to the user in the user's language (or the configured `language` preference).

> For an issue **"create"** request (write and file a new issue), such as "create an issue", "file a bug report" or "feature request issue", first follow the workflow in `../references/issue-creation.md` (decide type → write from template → duplicate check → save local md → approval gate → decide assignee → file it → compute branch name). For everything else, use the table below.

Arguments: $ARGUMENTS

## Goal → subcommand → details

Every command is `PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/github_cli.py <subcommand> {owner} {repo} ...`.

| Goal | Subcommand | Details |
|---|---|---|
| Write and file a new issue | `search-issues` → `get-output-path issue` → `create-issue` | `../references/issue-creation.md` |
| Read an issue · several · list · search | `get-issue [--with-comments]` · `get-issues` · `list-issues` · `search-issues` | `references/issues.md` |
| Edit an issue (title, labels, assignees, body) | `update-issue` | `references/issues.md` |
| Finish an issue (swap label + close in one call) · close · reopen | `finish-issue` · `close-issue [--reason completed\|not_planned]` · `reopen-issue` | §Finish an issue below |
| Check which "Done when" lines have their proof (read-only) | `issue-proof {owner} {repo} {number}` | `../references/issue-driven-work.md` |
| List closed done issues with no result evidence (read-only, for backfilling) | `evidence-gaps {owner} {repo} [--since YYYY-MM-DD] [--limit N]` | §Finish an issue below |
| Add · list · edit · delete comments | `add-comment` · `list-comments` · `edit-comment` · `delete-comment` | `references/issues.md` |
| List labels · add · remove one · replace all (**also removes non-status labels**) | `list-labels` · `add-labels` · `remove-label` · `set-labels` | `references/issues.md` |
| Add · remove assignees | `add-assignees` · `remove-assignees` | `references/issues.md` |
| Normalize title · branch name · commit template · issue doc path | `normalize-title "{title}"` · `create-branch-name "{title}" {number}` · `get-commit-template "{issue title}" "{issue URL}"` (or `{owner} {repo} --branch {branch}`, which fetches the issue) · `get-output-path issue` | `references/issues.md` |
| Attach · delete images and videos (attach as much as is useful, check first) | `upload-image` (mp4 too, with a GIF preview) · `delete-image` | `references/images.md` · `../references/evidence-attach.md` |
| Create · list · read · edit a PR | `create-pr` · `list-prs` · `get-pr` · `update-pr` | `references/prs.md` |
| PR comment · close · reopen · merge | `add-pr-comment` · `close-pr` · `reopen-pr` · `merge-pr` | `references/prs.md` |
| Fill release notes into the release PR body (CodeRabbit fallback) | `update-pr` | `references/prs.md` |
| Diagnose an Actions failure | `actions show-run\|joblog\|list-failed\|resolve-pr\|resolve-branch` | Routing below + `references/actions.md` |
| Run · rerun · wait for (several runs) · cancel workflows · list runs | `actions dispatch\|rerun\|wait\|cancel\|runs` | `references/actions.md` |
| REST call with no dedicated command (**instead of curl or reading the PAT yourself**) | `api GET\|POST\|PUT\|PATCH\|DELETE {owner} {repo} <path> [--out file]` (a relative path such as `actions/runs` gets the repo prefix) | `references/actions.md` |
| Repo list · details · README · languages · commits | `explore list-repos\|repo-detail\|readme\|languages\|commits` | `references/explore.md` |
| Create a repository (PAT user or org; `repo_exists` if taken) | `create-repo {owner} {name} [--private] [--description D] [--auto-init] [--dry-run]` | `references/explore.md` |
| Change repo visibility (**`--confirm` only after the user asked in this conversation**) | `update-repo {owner} {repo} --visibility public\|private [--dry-run] [--confirm]` | `references/explore.md` |
| Delete a repository (**destructive, irreversible; dry run first, `--confirm` only after the user asked**) | `delete-repo {owner} {repo} [--dry-run] [--confirm {owner}/{repo}]` | `references/explore.md` |
| List · create/update Actions secrets | `secrets list\|set` | `references/secrets.md` |
| Store and deploy readiness: is a store deploy ready, which secrets or files are missing, which wizard to run (read-only: workflows' secrets and files vs registered names, wizard per gap) | `secrets check {owner} {repo} [--project-root PATH]` | `references/secrets.md` |

## Calling the CLI

`PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py github <subcommand> [args]` (Windows: `python`). Later blocks write `{PYTHON} {SCRIPTS}/github_cli.py` for this entry point.
If that file is missing or answers `scripts_not_found`, find the scripts with the fallback block in `../references/script-invocation.md` §Fallback lookup block (`SKILL=pro-github`) and call `github_cli.py` directly.
`{PROJECT_ROOT}` is the git root. Read owner/repo once with `git remote get-url origin`.

## Before you start

**Config / PAT**: follow §2–3 of `../references/config-rules.md`. `github_cli` loads the PAT automatically from the `GITHUB_PAT` environment variable → `config.json` (per-repo `pat` first, then `github.global_pat`), so do not extract it at the call site.

> ⚠️ **Do not search for the config.** `config.json` lives only at the fixed path `{HOME}/.projectops/config/config.json`; read it directly with the Read tool. Plugin cache searches are **for scripts only**, and the config is not in there. Digging through the cache leads to a false "no config" and asks for an already registered PAT again.
> If the file does not exist, collect the PAT and repos interactively with §2–5 of `../references/config-rules.md` and save them (shared by all GitHub skills).

**Pick the repo**: take owner/repo from `git remote get-url origin` (`https://github.com/{owner}/{repo}.git` or `git@github.com:{owner}/{repo}.git`) and match it against config `repos`.

- If it matches, use that repo. If not, list the config `repos` with numbers and let the user choose.
- **If `$ARGUMENTS` names `owner/repo`**, skip remote detection and use that repo.
- If the primary working directory differs from the target repo (multi-repo worktrees), remote detection can be wrong. Pass the repo as an argument or pick from the list.

## Common rules

- **Do not guess response keys.** Get one value with `--field a.b` or shorten with `--brief`. Frequently read keys and global options: `../references/output-schemas.md`.
- **MCP-style subcommand standard** (`../references/mcp-subcommand-rules.md`). Output is always JSON: read `ok` for success, `code` for the branch (decide by code, not by wording), `summary`, and `next` (the command to call next).
- No long Python heredocs, temporary Python files, curl piped into Python, or one-off Python scripts. Pass arguments on the command line or as environment variables (the others break in Windows Git Bash).
- **Save bodies (issue, comment, PR) to a file and pass the path.** This preserves non-ASCII text, emoji and line breaks. Every body-taking command accepts the path as a positional or as `--body-file PATH`.
- **Transient errors**: the tool retries idempotent calls (read, edit, delete, replace) on 5xx and network drops by itself. `add-comment` checks whether the comment really went up even after a failure response and returns `reconciled: true`, so do not post the same comment again just because the response was lost.
- Destructive actions (merging or closing a PR, closing or reopening someone else's issue, label changes outside the pipeline) happen **only when the user explicitly asks**. Status changes in the work pipeline (start `status: in progress`, done `status: done`, cancelled `status: cancelled`) need no confirmation.
- Status labels exist in English standard form (`status: todo` and so on) and Korean form (`작업전` and so on). Whichever form you pass, the CLI maps it to the one the repo has (#776). Full mapping table: `references/issues.md`.

## Finish an issue (end of work: swap the label, then close)

When the work is done, **swap** the status label and close the issue. `pro-report` follows this recipe after posting the report (#819).

**The default is one `finish-issue` call.** It changes only the status label and keeps the others, such as `type:` and `area:`. The exception is `needs triage`, which it removes because the issue has been looked at.

**Before closing, post a result comment that repeats each `Done when` line with its proof (picture, log, numbers)**: ticked checkboxes, format in `../references/issue-driven-work.md`.

```bash
PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/github_cli.py finish-issue {owner} {repo} {issue_number}                       # done: status: done + close
PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/github_cli.py finish-issue {owner} {repo} {issue_number} --outcome cancelled   # cancelled: status: cancelled + close
PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/github_cli.py finish-issue {owner} {repo} {issue_number} --outcome in-progress # work started or remaining: label only
```

- Per-step results are in `steps` and `failed_steps`. If a step failed, call `finish-issue` again (idempotent).
- On `evidence_missing`: attach the result (capture via `upload-image`, run link, log excerpt or test table) as a comment, or add `Evidence: none — <reason>` to the report when there is truly nothing to show, then run `finish-issue` again.
- A warning `visual_evidence_recommended` means a UI issue has no picture, GIF or video in its comments. The issue is closed anyway; add before/after captures, and a GIF or mp4 (`upload-image` takes mp4) for motion, as a follow-up comment.

| Situation | Label (English standard / Korean) | Close |
|------|------------------------|------|
| Done | `status: done` / `작업완료` | `--reason completed` |
| Work remains | `status: in progress` / `작업중` | Do not close |
| Cancelled | `status: cancelled` / `취소` | `--reason not_planned` |

- Do not close with `update-issue --state closed`. Never close an issue that still carries an open status label.
- Close or reopen someone else's issue only when the user asks (`../references/common-rules.md` §Issue state rules).
- If the repo `CLAUDE.md` sets a different rule (for example, label only, no close), follow it.
- `set-labels` replaces **all labels** on the issue. If you pass only a status label, all `type:`, `area:` and `priority:` labels are removed.
- **Open `references/finish-issue.md` only** when the result has `warnings`, `failed_steps` or `evidence_missing`, when `finish-issue` cannot be used, to check "Done when" proof, or to list closed issues without evidence.

## PR: decision rules

- Before creating, check that the head branch exists on the remote with `git ls-remote --heads origin "{branch}"`, and pass `head` as `owner:branch` (prevents 422 with non-ASCII branch names).
- For a work PR, the base is the **development (release source) branch** (`version.yml` `metadata.development_branch` (old name `deploy_branch`), else `develop`, or the default branch if the repo has no development branch). Release PRs to `main` are created by `/pro-changelog-deploy`. If the user names a base, use it.
- The title comes from the issue: take the number from the branch name `YYYYMMDD_#number_title`, read the issue title and **strip emoji and `[tags]`** to get plain text. The body must include the link `- https://github.com/{owner}/{repo}/issues/{number}`. Details: `references/prs.md`.

## Actions: input routing (required)

The agent interprets the input. The CLI does not parse URLs and takes **one positional argument** (#622). If `next` is present, call it as is.

| User input | Extract | Subcommand |
|------------|------|-----------|
| `.../actions/runs/{run_id}` · `.../attempts/{n}` · a bare number | run_id | `actions show-run {owner} {repo} {run_id}` |
| `.../actions/runs/{run_id}/job/{job_id}` | job_id | `actions joblog {owner} {repo} {job_id}` |
| `.../pull/{pr}` or "PR 883" | pr | `actions resolve-pr {owner} {repo} {pr}` |
| Branch name or "main build" | branch | `actions resolve-branch {owner} {repo} {branch}` |
| `.../actions` · empty input · "the build failed" | none | `actions list-failed {owner} {repo}` |
| `.../actions/workflows/{file}.yaml` | none | `actions list-failed {owner} {repo}` (filter the result by that workflow name) |

Flow: find the failed run → `show-run` (failed job and step) → `joblog` (by default the `##[error]` lines and the output before them; `--grep` · `--tail` · `--out`) → diagnose the cause. Details: `references/actions.md`.
The action name always comes right after `actions` (`actions show-run {owner} {repo} {run_id}`). If the order is wrong, `next` in the `bad_args` response gives the correct command.

## Failure code → next action

| code / verdict | Meaning | Next action |
|---|---|---|
| `set-labels` `warning` | Non-status labels (`removed`) were removed too | If unintended, restore them with `add-labels` from `next` |
| `merge-pr` `not_mergeable` · `sha_mismatch` · `method_not_allowed` | 405 conflict / failed checks / draft · 409 · 422 rebase not allowed | Tell the user the cause and wait for instructions |

**Open `references/failure-codes.md` only** when a call returns `ok: false`, a `*_warning` or a `computing` verdict and its `next` does not settle it.

## Shared references

| Document | Read when |
|---|---|
| `../references/common-rules.md` | Always, at start: absolute rules, confirmation gates, issue state, push |
| `../references/work-start-protocol.md` | Before changing code: branch and issue checks, worktree question |
| `../references/commit-convention.md` | When proposing a commit message or choosing its type |
| `../references/sensitive-info.md` | Right before saving an artifact or posting to GitHub: masking table, self-review |
| `../references/evidence-attach.md` | When attaching screenshots, logs or results to an issue or comment |
| `../references/agent-conduct.md` | When a tool is missing or you are about to say it cannot be done |

## Customize

Your own language, tone and rules apply: see `../references/preferences.md`. Read them once at the start: run the snippet in `../references/preferences.md` with `SKILL_ID=pro-github`.
Keys for this skill: `template` (extra issue-body sections), `examples` (applied in `../references/issue-creation.md` step 3) plus the common `language`, `tone`, `rules`.
Preferences change presentation only; approval gates, secret protection and `--dry-run` stay in force.

## Project knowledge on issue completion

Only when the repository's `version.yml` has `knowledge.capture_events`: after closing, open `references/finish-issue.md` §Project knowledge.
