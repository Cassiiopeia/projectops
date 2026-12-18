---
name: pro-skill-bug
description: "Report a suspected projectops skill bug from this session: gather facts from the transcript, strip personal data, file an issue, return to the task. Use, even if unsure, when a pro-* tool result disagrees with reality, you loop or work around a skill, or the user asks 'is this a bug?'."
---

# Skill Bug Report

## When to use

- A projectops tool (`pro-launch`, `pro-github`, `pro-changelog-deploy`, ...) returned something that does not match reality
  (example: `web click` said `URL and title unchanged` while a popup window really opened)
- You are going in circles: the same command again and again, or guessing at causes
- You had to work around the skill (`web script`, raw `adb`, raw `curl`, hand-written Python) to finish
- You stated a cause and then had to take it back
- The user says something like "is this a bug?", "the tool is acting weird"
  (Korean: "이거 버그 아냐?", "projectops 버그 같아", "도구가 이상해", "왜 자꾸 같은 거 해")
- **Call it even when you are not sure.** Whether it really is a bug is decided later, not here.
- Not this skill: a bug in the user's own app (that is their repo's issue), fixing the skill (a separate projectops session does that with superpowers).

## Automatic entry (the watch hook)

In Claude Code, the extras plugin's hook (`hooks/skill_bug_watch.py`) watches every projectops CLI and, on a suspected bug,
tells the main agent to start this skill in a **background subagent** with a session id and an alarm number. Five rules:

| Rule | Fires when |
|---|---|
| `workaround_after_failure` | a projectops command failed, then within 7 Bash calls (projectops calls count; the same command succeeding ends the wait) the same job was done by hand: launch → `adb`/`xcrun`/`idb`/`maestro`/`osascript`/CDP; github, changelog-deploy, report, oss-consult → `gh`, `curl api.github.com`, code calling `api.github.com`; commit → `git commit`; init-worktree → `git worktree add`; figma → `api.figma.com` |
| `missing_feature_reported` | the tool itself answered that it has no such feature (`not_supported`, `unsupported_*`, `unknown_*`), once |
| `usage_error_repeated` | the same subcommand's argument error twice (an `invalid choice` here is kind `missing_feature`) |
| `same_failure_repeated` | same subcommand and code three times (`lock_held`, which says to wait and take the lock again, never counts) |
| `cli_crash` | a traceback inside a projectops file |

Using another tool from the start, with no projectops failure before it, is not a bug and never fires.
At most 3 per session. Off: `"skill-bug": {"auto_report": false}` in `config.json`.

When you are that subagent, the reader of your issue is **an agent that will get only the issue** and must reproduce and fix it
without asking anyone. Do not reproduce or analyze yourself; collect facts so they can. Run, in order:

1. `B alarm --session-id ID [--alarm N]` → the rule, skill, subcommand, code, kind, failed call id, workaround and calls in between, failure count.
   If it says `alarm_not_found`, use `B excerpt --session-id ID --around <word>` instead.
2. `B excerpt --session-id ID --tool-use-id <alarm.tool_use_id>` → `anchor` (the failed call and its **full** result), `flow` (every tool call around it,
   including the workaround and its result), `agent_notes` (what the agent said it was doing), `setup_commands` (earlier projectops commands that built the state).
   A call made in a subagent is read from that subagent's transcript; `path` names the file read.
3. `B context --session-id ID` → OS, Python, the working folder at the time and whether it is a git repo, CLI path and version, installed versions, harness (claude, codex, omp, pi) and its version.
4. Write the body with the **automatic report template** below, then do Steps 4–7 (images, redact, look for duplicates, send) without asking anyone.
   Your final message is one line: the issue link and whether it was new or a comment.

### Automatic report template

Keep the bug report headings. Every item is required; write "none" rather than dropping one.

~~~markdown
Detected automatically: <rule> on <skill> <subcommand> (code: <code>, kind: <kind>)

## Description
<What the agent was trying to do (from agent_notes and the parent's one line) and what happened instead, 1-3 sentences.>

## How to reproduce
Preconditions: <setup_commands, or "no projectops command ran before it">; working folder <is / is not> a git repo<, branch>.
1. `<exact command>`  ← one per line, copy-paste runnable, values already masked
2. ...

## References
<details><summary>Raw result of the failed call</summary>

```json
<anchor.result, as is>
```
</details>

| # | Tool | Command | Result (first line) |
|---|---|---|---|
| <flow rows in order; mark the failed call and the workaround> |

Workaround: `<alarm.workaround>` → <its result from flow>
Detection: rule <rule>, <calls_between> call(s) between failure and workaround, failure count <failure_count>.
User's words: <quoted, or "none">

## Expected behavior
(Suspected) <what the tool should have done; never state a cause as fact>

## Environment
<every field of B context>

Transcript (maintainer's machine only): session <id>, <path with ~>
<!-- projectops-auto-report key=<alarm.key> -->
~~~

- Title: `❗[Bug][<skill>] <symptom>`; when kind is `missing_feature`, `⚙️[Feature][<skill>] <the missing capability>`.
- Labels: `status: todo,needs triage,area: skills` plus `type: feature` when kind is `missing_feature`, else `type: bug`.
- Duplicates: before `search-issues`, run `G list-issues Cassiiopeia projectops --labels "needs triage"` and look for the same `key=` marker
  in an open issue's body (`G get-issue ...` if needed). Same key → `add-comment` with the new flow and environment, not a new issue.

## What this skill does — and only this

Collect facts → strip personal data → send to `Cassiiopeia/projectops` → return to the task you were doing.

It does **not** judge whether it is a bug, analyze the cause, change any code, or ask the user for approval.
It does not use the `pro-github` issue-creation procedure (`issue-creation.md` — approval gate, local copy); it calls the CLI directly.
Keep it short: the user is in the middle of other work.

## Commands

```bash
B(){ PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py skill-bug "$@"; }
G(){ PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py github "$@"; }
```

If `B` answers `scripts_not_found` or `bad_args` (or the entry point is missing), define it on the CLI next to this file instead:
`B(){ PYTHONIOENCODING=utf-8 python3 "<this skill folder>/scripts/bug_cli.py" "$@"; }` with the absolute path of the folder this
SKILL.md is in. On Windows use `python`. Every `B` command prints one JSON line with `ok`, `summary` and `next`.

| Command | What it gives |
|---|---|
| `B alarm [--session-id ID] [--alarm N]` | The evidence the watch hook saved for an alarm (automatic reports) |
| `B locate [--session-id ID]` | The transcript file of this session (or of the given session) |
| `B excerpt [--session-id ID] [--last 40] [--around TEXT] [--max-chars 4000]` | projectops commands with their results, user messages after them, skills used, image paths — already masked |
| `B excerpt ... --tool-use-id ID [--window 8]` | Adds the failed call with its full result, every tool call around it, the agent's notes and the setup commands |
| `B context [--session-id ID] [--command TEXT]` | OS, Python, working folder and git state at the time, CLI path and version, installed versions |
| `B draft-path` | Where to write the issue body (in the OS temp folder, `<temp>/projectops[-uid]/skill-bug/`) |
| `B redact --file PATH --in-place` | Masks tokens, passwords, Cookie/Authorization, emails, phones, resident and business registration numbers, values typed into forms, and turns your home folder into `~` |

`--around TEXT` centers the excerpt on the first call whose command or result contains TEXT. Use it for an earlier part of a long session or for a past session.

## Steps

1. **Find the transcript.** `B locate`. If it fails, the user can name the session; pass `--session-id`.
2. **Read the excerpt.** `B excerpt` (add `--around` with a word from the moment it went wrong). If the start of the story is missing, raise `--last` and read again.
3. **Write the body** at `B draft-path`. Put in **as much as you can** — the person fixing it needs the wide picture, because these skills do a lot:
   - **Goal**: what you were trying to do
   - **Flow**: in order, which site / app / simulator / emulator, which screen, which action, which command
   - **Tool result**: what the projectops command returned (quote the key lines exactly)
   - **Observed**: what really happened
   - **Suspected**: why you think the tool is wrong — keep it apart from Observed, and do not state a cause as fact
   - **Workaround**: what you did instead, if anything (the exact command or script)
   - **Logs**: the relevant part of any log the tool pointed to, or of `logs` output
   - **User's words**: what the user said about it, quoted as written
   - **Environment**: OS, browser or device, skill version if shown
   - **Transcript**: session ID and the transcript path written with `~` for your home folder (so the maintainer can find it on their own machine)

   Follow the section headings of `.github/ISSUE_TEMPLATE/bug_report.md` (Description, How to reproduce, References, Expected behavior, Environment).
   **Write the title and all prose in English, whatever language the user speaks** (the readers of this repository are international).
   Keep raw tool output and commands as they are. Quote the user's words in English with the original after it in parentheses.
   This covers comments on an existing issue too.
4. **Images.** Open every screenshot from `excerpt.images` (and any you took for this) **one by one and look at it.**
   Upload only those that show no personal data: `G upload-image Cassiiopeia projectops <files...>`, then put the returned markdown in the body.
   A screenshot that shows a name, address, birth date, account, ID number or document contents is left out — say in the body that it was left out and what it showed.
   If the upload fails (for example you have no write access to that repository), leave the images out and describe in words what each one showed.
5. **Strip personal data — this step can never be skipped.**
   - `B redact --file <body> --in-place`
   - Then **read the whole body yourself.** Remove anything that identifies a person or a business: names, addresses, birth dates, account numbers, certificate or document contents, logins.
     The mechanical rules do not catch names or addresses.
   - URLs are fine to keep (they help reproduce it). Remove one only if it carries something sensitive, such as a token in the query.
   - The service name (for example Hometax) and the screen structure are fine to keep.
   - Page text often contains the logged-in user's name (a header like "Hong Gildong | Log out"). Remove it.
6. **Look for the same issue.** `G search-issues Cassiiopeia projectops <skill> <symptom words in English>`, then once more with the user's own words.
7. **Send.** Run `B redact --file <body> --in-place` once more right before sending, so anything you added or changed after step 5 is masked too.
   - An open issue about the same skill and the same symptom → `G add-comment Cassiiopeia projectops <number> --body-file <body>`
   - Otherwise → `G create-issue Cassiiopeia projectops "❗[Bug][<skill>] <symptom>" <body> --labels "status: todo"`
     (automatic report: the title and labels from the automatic report template)
8. **Return.** Tell the user one line with the link, then continue the original task.

## Rules

- Do not paste the transcript as a whole. Pick the lines that tell the story.
- Do not decide "it is not a bug" and skip sending. If it was worth calling, send it.
- Do not fix the skill here, even if the fix looks obvious. Put your idea under Suspected.
- The target repository is always `Cassiiopeia/projectops`, whatever repository you are working in.
