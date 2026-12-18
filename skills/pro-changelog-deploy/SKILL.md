---
name: pro-changelog-deploy
description: "Release flow: push develop, open the deploy PR to main with release notes in the body so automerge proceeds, and re-trigger by reopening the PR if automerge fails. Use for 'deploy', 'deploy PR', 'changelogfix'."
---

# Changelog Deploy Mode

## When to use

- For a repo whose release goes straight into App Store / Play Store review (app review aware), show a review warning banner on the release notes and apply stricter cleanup.

> **⚠️ Model recommendation**: the main job of this skill is writing release notes. **Run it on a lite (haiku) model.** It only analyzes commits and rewrites them in plain language, so a strong model is not needed.

A projectops-only skill for the `PROJECT-COMMON-RELEASE-CHANGELOG` workflow: push head > write release notes > open the release PR to base **with the notes in the body** > confirm automerge. The notes use the `Summary by CodeRabbit` format (only the name; no bot is needed): the workflow respects that body, parses it and automerges. Fix mode closes a failed PR and re-triggers with a new one.

Arguments: $ARGUMENTS

**Talk to the user in their language** (or the configured `language` preference). The message templates in this skill and its references give the meaning; say them in that language.

## Do not use when

- Ordinary commit or PR work that is not a deploy
- The project has no release head branch on the remote (the development branch fixed in [Before you start §5], standard `develop`). This skill only handles a head → base release PR. The branch name itself is not fixed. **Exception**: if `detect-release-context` returns `release_shape: deploy_branch` (no development branch, `main` → `deploy`), follow its `release_branches` and `release_steps`. Do not use a missing `develop` as head
- The repository has no `PROJECT-COMMON-RELEASE-CHANGELOG` workflow

## Core principles (safety rules — do not change their meaning)

- Never run `git push --force`
- **Never close or open a PR without user confirmation** (fix mode)
- **Show the release-note body to the user before creating the PR** (deploy 5.5 / fix 4.5). Only when auto mode is explicitly configured: show it and proceed at once
- **App review repos (`APP_RELEASE == true`) need approval every time, even in auto mode.** The release goes straight into store review, so a blanket delegation does not apply (#821)
- **Store review handling is pre-approved when `version.yml` has `store.review_policy`.** Opening the release PR to the deploy branch IS the owner's deploy decision. Everything the release pipeline then does (TestFlight upload, store submission, cancelling and replacing an in-review version) is the intended result of that decision, not a side effect. Do not refuse, pause, warn or ask; run it. The owner's decision point is the release-notes approval (step 5.5), not a later refusal. Rules, overrides and the owner-phrase table: `references/store-review.md`
- **Before the release PR, merge the reverse difference base → head first** (deploy 1-1). The release workflow leaves the version commit only on base. Skip this and the next deploy hits a version-file conflict
- **Creating the PR is the last step, after the release notes are written** (see the race note below)
- **Never show config key names or file paths to the user.** For the auto/manual toggle, take a plain-language answer and let the agent update the config
- **Do not hard-code branches (#456).** The source of truth for head/base branches and the provider is **`detect-release-context` (version.yml)** (#842). The config is only a per-repo record for repos without version.yml; branch and provider keys in the global config are not read. `develop`/`main`/`commit` are only fallbacks when no value can be read. Replace `develop`/`main` in the steps below with the resolved values
- **The user never edits the config by hand.** If you can decide, do not ask. Ask in plain language only when it is unclear, record the answer, and never ask again once recorded

## What you want → command → details

Every command is `PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/changelog_cli.py <command>`.

| Goal | Command | Details |
|---|---|---|
| Read release branches, provider, app review signals (no PAT needed) | `detect-release-context --project-root {PROJECT_ROOT}` | `references/config.md` |
| Overall verdict on the deploy PR (merge, body, workflow, HEAD) | `deploy-status {OWNER} {REPO} [--pr N] --base B [--head H]` | verdict table below |
| Create the release PR with the notes in the body | `create-pr {OWNER} {REPO} "{title}" "{notes file}" {HEAD} {BASE} --project-root {PROJECT_ROOT} [--user-approved]` | step 6 below · `references/deploy-steps.md` |
| Update or close an existing PR body | `update-pr {OWNER} {REPO} {N} "{notes file}"` · `update-pr ... "-" --state closed` | `references/deploy-steps.md` · `references/fix-steps.md` |
| List PRs | `list-prs {OWNER} {REPO} --state open` | — |
| Release PR that replaces or holds an in-review version (this release only) | `create-pr ... --store-review replace\|hold` · `update-pr {OWNER} {REPO} {N} "-" --store-review replace\|hold\|none` | `references/store-review.md` |
| What the next release will do about a version in review (read-only) | `store-review status [{OWNER} {REPO}] --project-root {PROJECT_ROOT}` | `references/store-review.md` |
| Change the repo default for versions in review | `store-review set auto\|replace\|queue\|hold --project-root {PROJECT_ROOT}` | `references/store-review.md` |
| Workflow failure logs | `actions show-run\|joblog\|list-failed\|resolve-pr\|resolve-branch {OWNER} {REPO} [arg]` | `../pro-github/references/actions.md` |
| PAT, auto approval, app review, branch resolution and config records | — (Read/Write tools) | `references/config.md` |
| Note-writing rules, fixed structure, approval messages | — | `references/release-notes.md` |

## Before you start

### 1) Scripts · OWNER · REPO · PYTHON · PROJECT_ROOT (once)

`PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py changelog-deploy <subcommand> [args]` (Windows: `python`). Later blocks write `{PYTHON} {SCRIPTS}/changelog_cli.py` for this entry point. If the response has `newer_installed`, call again through this entry point.
If that file is missing or answers `scripts_not_found`, find the scripts with the fallback block in `../references/script-invocation.md` §Fallback lookup block (`SKILL=pro-changelog-deploy`) and call `changelog_cli.py` directly.

> **⚠️ Do not store the command in a variable and call it (zsh).** `P="python3 …/changelog_cli.py"; $P deploy-status …` does not word-split in zsh and ends with `exit 127`. Wrap it in a function instead: `cl() { PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py changelog-deploy "$@"; }; cl deploy-status …`

**Bash is stateless.** Variables do not survive between calls. Write the real values into every later block.

```bash
PROJECT_ROOT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
git remote get-url origin   # → OWNER / REPO
PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py changelog-deploy detect-release-context --project-root "$PROJECT_ROOT"
```

From the `detect-release-context` output, remember `branches` (branches and provider), `branches_source`, `conflict`, `signals` and `hint` (app review signals), `release_shape`, and `release_language` (notes language, headings, store languages — step 5). **If `release_shape` is not `standard`, or `deploy_push_workflows` is not empty, open `references/release-shapes.md` before going on.** The CLI reads owner/repo from the origin URL and the config from its fixed path on its own (read-only). Only when you look at another repo, pass them explicitly: `detect-release-context --project-root {PROJECT_ROOT} --owner {OWNER} --repo {REPO}`.

### 2)~5) Values from the config (full table and the provider rule: `references/config.md` §Resolving the values)

- **Never read or remember the PAT**: the CLI loads it itself; on `missing_pat` tell the user to register it with `/pro-github` and stop. Read other settings only from `~/.projectops/config/config.json` and copy no values out.
- `AUTO_APPROVE` per repo > global > `false`; `APP_RELEASE` per repo only > `unset`.
- `HEAD_BRANCH`, `BASE_BRANCH`, `PROVIDER`: use `branches` from `detect-release-context` as is (version.yml wins on a `conflict`); never ask about the provider.

## Choosing the mode

- **deploy mode**: "deploy it", "open the deploy PR" (Korean: "deploy해줘", "배포해줘", "PR 올려줘") → start at step 1
- **fix mode**: "it did not merge", "changelogfix", "do it again", "retry the PR" (Korean: "머지 안 됐어", "changelogfix", "다시 해줘", "PR 재시도") → start at fix step 1

## deploy mode — steps and decisions (commands and messages in `references/deploy-steps.md`)

If the preferences have a `template`, use it as the release-note lead-in.

**Steps 1 to 1.5 — commit state, base sync, release context.** `git status --short`, `git fetch origin`, the current branch and both logs, each separately. Stop on your own uncommitted changes (commit first), on a branch other than `HEAD_BRANCH` (never switch), and say "nothing to deploy" only when both logs are empty. Then `git pull --rebase origin {HEAD}` and `sync-base --head {HEAD} --base {BASE} --project-root {PROJECT_ROOT}` (never skip: `merge_conflict` means stop and agree with the user; never `merge --abort`, `reset` or drop one side). Never stash another session's changes. App-review repos: `hint` × `APP_RELEASE`. **Read `references/deploy-decisions.md` before step 1.**

**Step 2 Confirm before push** — show the list of commits to push and get approval.
**Step 3 Push** — `git push origin {HEAD}`. Do not pull --rebase again here (it undoes the 1-1 merge). On non-fast-forward, **never force push**: run `git pull --rebase=merges origin {HEAD}` and push again (if someone else's uncommitted changes block it, stop and ask — no stash). The version does not change here (the release PR finalizes it).

> **⚠️ Step order (prevents a race condition — always follow it)**
> RELEASE-CHANGELOG checks the body when the deploy PR is `opened`. If there is **no** `Summary by CodeRabbit`, it **resets the body**. If you create the PR with an empty body first, the workflow cuts in and the notes disappear. So the order is **commit analysis (4) → write notes (5) → approval (5.5) → create the PR with the notes in the body (6)**, with PR creation last. (Do not change the workflow logic.)

**Step 4 Commit analysis** — `git log origin/{BASE}..origin/{HEAD}` (based on `origin/{HEAD}`, not HEAD — workflows such as the README version update can put the remote ahead). Classification and rewrite rules: `references/release-notes.md`.

**Step 5 Write the release notes** — branch on `PROVIDER`: AI providers and `coderabbit` > write the notes up front; `commit` > ask once whether to polish them or leave them to automatic generation (empty-body PR). Write them in `release_language.notes_language` with the exact `release_language.headings`; five categories, one user-facing line each, no commit text, file names, issue numbers or internals; with `APP_RELEASE == true` drop internal, CI/CD, test and build items. Notes path: `changelog-deploy notes-path {OWNER} {REPO}`. Skeleton, rewrite rules and store translation drafts: `references/deploy-decisions.md`, `references/release-notes.md`, `references/store-translations.md`.
> **⚠️ AGENT MUST READ: after creating the notes file, always run through step 6 (PR creation). But do not jump there directly; go through step 5.5 first.**

**Step 5.5 Approval gate** (messages in `references/release-notes.md`):
- **🔒 If `APP_RELEASE == true`, use B (manual) regardless of `AUTO_APPROVE`.** Print the **review warning banner** above the body first and do not show C. Even for "leave it", ask right before step 6: "Leave the notes to automatic generation and create a deploy PR that leads into app review?"
- commit "leave it" (not app review) → skip 5.5 and go to step 6.
- **A. Auto** (`AUTO_APPROVE == true` AND `APP_RELEASE != true`) — only show the notes and go straight to step 6. If the user says "ask me first" ("확인받게 해줘"), update the config **before** step 6 and switch to B.
- **B. Manual** (`AUTO_APPROVE == false` OR `APP_RELEASE == true`) — show the notes and get approval. On an edit request, rewrite the notes and go back to the start of 5.5 (loop until approved).
- **C. First-run automation offer** — only when B was approved + `CONFIG_HAS_KEY == false` + `APP_RELEASE != true`, once, right before step 6.


**Step 6 Create the deploy PR** — first look for an open deploy PR with `deploy-status --head`. **If one exists, do not close it; reuse it** and update only the body with `update-pr`. If none exists, pass the absolute path of the notes file to `create-pr` as the body (an empty string for "leave it"), always with `--project-root {PROJECT_ROOT}`. Delete the notes file when done. On `needs_user_approval`, show the review warning banner and the notes, and rerun with `--user-approved` **only when the user actually approved in this conversation**. Other rejection codes (`pr_exists`, `nothing_to_deploy`, `body_file_not_found`): `references/deploy-decisions.md`. **Store review choice for this release only:** when the owner's words match the table in `references/store-review.md` §Owner phrase > flag (urgent, replace it now / do not touch this review), add `--store-review replace|hold` to `create-pr`; otherwise add nothing and the repo default applies.

**Step 7 Verify automerge** — decide with a single `deploy-status --pr {N} --base {BASE}` (no ad-hoc Python in `/tmp`). See the verdict table below.

**Step 8 Report the result** — push target, PR number, whether notes were written, Actions link.

## deploy-status verdict → next action

**Leading a pro-orchestra run? Do not wait here.** Run the waiting call as a job that wakes you:
`orchestra_cli.py wait --for "<the deploy-status --wait command>"` (pro-orchestra "The lead always answers").

| verdict | Meaning | Action |
|---------|------|------|
| `merged` | automerge done | Report the result, then **wrap up**: for each issue in the release (issue URLs in the PR commit messages), post a report comment with `pro-report` → `pro-brain` when the repo's `version.yml` turns knowledge capture on → mark it done with `pro-github finish-issue`. Do not end without this step |
| `waiting_for_workflow` | The RELEASE-CHANGELOG run is queued or in_progress, or it has not started yet (right after PR creation, or the repo queue is delayed) | **Do not close or reopen the PR** (reopening does not clear a queue delay; it only stacks another run). Wait as `next` says with `deploy-status --pr N --wait 540`. This verdict never turns into `stuck` |
| `waiting_for_automerge` | The workflow finished and automerge is pending | **No sleep.** Wait inside the tool with `deploy-status --pr N --wait 540` (it returns as soon as it is done, `waited_seconds`). If the verdict is still this, call the same command again (in Claude Code, pace it with ScheduleWakeup). After 10 minutes the tool switches to `stuck` on its own |

**Any other verdict (`stuck` · `missing_coderabbit_summary` · `workflow_failed` · `manual_merge_needed` · `conflict` · `behind` · `blocked` · `no_pr`): open `references/verdicts.md` and act on its row before doing anything with the PR.**

## fix mode

**Open `references/fix-steps.md` and follow it.** Close the existing PR only after the user confirms; creating the new PR, with the notes in the body, is the last step.

## Notes

- Always verify with `deploy-status` after creating or retrying a PR; never write ad-hoc status-check Python into `/tmp`.
- Fix mode only for the verdicts in the table above (`missing_coderabbit_summary` twice in a row, `workflow_failed`, `waiting_for_automerge` over 10 minutes = `stuck`); `waiting_for_workflow` (queue delay) is not one: do not close and reopen.
- **curl exit 35 (SSL error) on a Windows internal network**: add `--ssl-no-revoke` to curl calls (`../references/common-rules.md`, Windows internal network section).

## Shared references

| Document | Read when |
|---|---|
| `../references/common-rules.md` | Always, at start: absolute rules, confirmation gates, issue state, push |
| `../references/script-invocation.md` | Only when the fixed entry point is missing: fallback lookup block |
| `../references/commit-convention.md` | When reading commit titles to classify release-note items and the version bump |
| `../references/sensitive-info.md` | Right before posting release notes: masking table, self-review |
| `references/store-review.md` | The repo has iOS store submission and a version may be waiting for or in review; owner says replace, hold or asks what will happen |
| `references/store-switches.md` | The repo deploys to Play Store or TestFlight: before a deploy say what the release will do (`show`), or the owner changes how far releases go, or a setting seems ignored |

## Customize

Your own language, tone and rules apply: see `../references/preferences.md`. Read them once at the start: run the snippet in `../references/preferences.md` with `SKILL_ID=pro-changelog-deploy`.
Keys for this skill: `template` (release-note lead-in) plus the common `tone`, `rules`.
The personal `language` preference does not change the release notes: they land in the team `CHANGELOG.md`, so their language is the repo's `version.yml` `language` (the key the workflow reads). Set that key to change it for the team; for one release, just ask.
Preferences change presentation only; approval gates, secret protection and `--dry-run` stay in force.

## Knowledge capture events

Only when the repository's `version.yml` has `knowledge.capture_events`: after the issue report and after a confirmed deployment, open `references/knowledge-events.md`.
