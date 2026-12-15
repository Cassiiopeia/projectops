---
name: pro-pm
description: "See the whole project over several repos: running, waiting for a person, done today, missing evidence; split loose talk into issues after a duplicate search; list decisions the person must make; day digest. Use for 'where do we stand', 'what is missing'."
---

# Project management mode

## When to use

- "Where do we stand?", "what is running", "what waits for me", "what is missing evidence", "end-of-day digest"
- A loose conversation ("we should also do A, and B is broken, and C...") that must become separate issues
- Not this skill: one issue or PR action is `pro-github`; starting and watching workers is `pro-orchestra`; implementing is the repo's own flow.

The principle behind it is in `../references/issue-driven-work.md`: every piece of work has an issue, the issue holds the evidence, chat is not a record.

## What is code and what is you

**Code (`pm_cli.py`, same input gives the same answer, read-only on GitHub):**

| Want | Command |
|---|---|
| Per repo: running, waiting for a person, done in the window, missing evidence, label problems | `status [--repos o/a,o/b] [--since YYYY-MM-DD]` (no `--repos`: the origin of the working folder; GitHub URLs work too). `--since` defaults to today (UTC): "done" and "opened" cover that day only, so pass an earlier date for a week |
| Only what waits for a person (feedback or needs-review label, or a `Decision needed:` comment line) | `waiting --repos ...` |
| Closed done issues without evidence, status label problems, repos without status labels (`--ledger` renders a markdown table) | `gaps --repos ... [--ledger]` |
| Numbers of the day: opened, closed done, merged PRs, evidence, running, waiting | `digest --repos ...` |
| What was learned about this owner and repo (not tied to `--repos`) | `memory list\|add\|confirm\|correct\|delete` |

**You (judgement, `references/judgement.md`):** split loose talk into issues, give each a priority with a reason, word each decision as one question with a recommendation, decide what counts as good evidence for this change, write the digest prose.

## Calling the CLI

`PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py pm <subcommand> [args]` (Windows: `python`).
If that file is missing or answers `scripts_not_found`, find the scripts with the fallback block in `../references/script-invocation.md` §Fallback lookup block (`SKILL=pro-pm`).
For work older than today pass an earlier `--since` (a plain "what is open" needs none: `running`, `not_started` and `waiting` always cover every open issue). Pass each subcommand and its flags as separate arguments (`gaps --ledger`, not one quoted string). With `--ledger` the answer's `ledger` field is a markdown table inside the JSON: print it as is. The CLI never changes GitHub. Every change goes through `pro-github`.

## Procedures

### Status, waiting, digest
1. Run the command for the repos in play; without `--repos` it reads the working folder's repo, so a plain "what is open here" needs no question (ask only if that folder has no GitHub origin).
2. The answer may carry `memory`: rules this owner confirmed or the tool saw twice. Follow them; if one is marked `verify`, say it may be stale.
3. "What next?" is answered with one recommended next step, chosen in this order: a decision that waits for the person, evidence missing on a done issue, a status label problem, then the running issue closest to done (the one whose pull requests are all merged; the CLI does not rank them, check with `pro-github`) (reason: the person is the bottleneck, and unproven work is not done). Report in the user's language: running, `not_started` (open, not running or waiting; name the few that matter), waiting (each as one question with your recommendation), done today, gaps. Name what the CLI could not read (`errors`, `unread_comment_numbers`, `evidence_unknown`, `is_merged_pr_list_cut`).

### Fill gaps
- Evidence: add it with `pro-github add-comment` **only if you verified it yourself**; otherwise name the worker or person who must. No invented evidence, no secrets, no private photos.
- Labels: `finish-issue` for state. Repos without status labels: report first, offer the one-time label setup (`pro-oss-consult label ... create`), change old issues only after the person reviewed the list. Leave `good first issue` issues to contributors.

### Loose talk > issues
1. Split into one issue per piece of work. Run `pro-github search-issues` for each candidate title first; existing ones get a comment, not a duplicate.
2. Show the list (title, type, priority with a reason). Create after approval through `pro-github create-issue` (`../references/issue-creation.md`).

### Learning
- The tool records recurring gaps itself. When an answer carries `learn_hint`, ask the person once; if they give a rule, `memory add --kind ... --repo ... --text "<rule>"` (add `--confirmed` only when they said so). Otherwise record nothing.
- Learn per owner and repo: how priorities are decided, which evidence was accepted or sent back, which work may run without asking, corrections ("not this, that").
- Never write secrets, personal data or chat text. The person can list, correct and delete items on request.

## Shared references

| Document | Read when |
|---|---|
| `../references/issue-driven-work.md` | Always: the principle and evidence kinds |
| `../references/memory-principles.md` | Changing how memory works |
| `../references/common-rules.md` | Always, at start |
| `../references/sensitive-info.md` | Before posting evidence or a digest to GitHub |

## Customize

Your own language, tone and rules apply: see `../references/preferences.md`. Read them once at the start with `SKILL_ID=pro-pm`.
Keys for this skill: the common `language`, `tone`, `rules` only.
Preferences change presentation only; the read-only rule and the memory rules stay in force.
