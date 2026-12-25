# Orchestra protocol

Rules the CLI enforces and rules you apply. Settings named here are in `config.md`.

## Run state

```text
~/.projectops/work/orchestra/<project>/
  current.json                 pointer to the active run
  runs/<run-id>/               run.json, ledger.json, roster.json, decisions.json + decisions.md, handoff.md, checkpoints/<task-id>/
~/.projectops/log/orchestra/<project>/    messages.jsonl, metrics.jsonl
<OS temp>/orchestra/                      worker briefs (drafts)
```

`<project>` is the repo key (`owner-repo`, else the folder name; a linked worktree counts as its main repo). `--run <id>`
finds a run from any folder, since run ids are unique across projects. Every write takes a file lock and replaces the file
atomically, so several sessions can call the CLI at once. Never edit these files by hand; `status` shows the live state.

Task statuses: `todo` > `claimed` > `running` > `reported` > `verified`; also `failed`, `interrupted`, `cancelled`.
A task whose `depends_on` are not all `verified` cannot be claimed; a `review` or `ui-review` task needs them `reported` or `verified`. `claim` refuses a task whose `--scope` overlaps a
running one unless `--allow-overlap` (`dispatch` takes it too, also with `--session`; the worker's claim then carries it). Never in the way:
a task that only reads a fixed commit (a group member, or `--machine` without `--branch`), a `verify` task, a task of the same agent,
and a task of an agent that registered another worktree (`agent register --worktree`) than the one holding the files.

Workers on another machine and members of a group get another brief and answer with a JSON block: `machines.md`.

## Messages

Every message between sessions goes through `send --from ROLE --to ROLE --kind K --task tN --text-file F`. It checks the
message, counts it, logs one line (first 200 characters) and returns the runtime call that delivers it; you make the call.

| kind | from > to | reply |
|---|---|---|
| `order` | lead > worker | one `report` or one `question` |
| `report` | worker > lead | none: the lead acts (verify, fail, next order) |
| `question` | worker > lead | one `answer`; questions for the user go to `decide add`, not to chat |
| `answer` | lead > worker | none |
| `handoff` | lead > successor | the successor runs `lead take`, sends nothing back (only a handoff may go without `--task`) |

- Workers talk only to the lead, never to each other or to themselves.
- `--to ROLE` finds the owner of the task when `--task` names a task that role owns, else the holder of the role: the lead,
  or a child registered with `agent register --role ROLE` (it holds the role from the moment it is registered).
- No kind, or a short follow-up with no status change since the last message, is an acknowledgement and is refused (`ack_not_sent`).
- The lead's reply to a `report` is refused (`no_reply_expected`) unless the task's status changed since. An `order` is not a reply and passes (an acknowledgement-length one is still refused). A worker's `question` or `report` to the lead is never refused this way, and a question is never refused for being short.
- **Repeats**: only the same text (same sender and kind, no status change since) is refused (`repeated_message`); say what is new
  and send again. More than `loop_guard.max_messages_without_status_change` (4) messages for one task and pair without a status
  change are still sent: the lead is told in one line. No count stops a message.
  The user's answer lets messages flow again.
- Each message starts with a header line naming its kind, task and reply rule.

## Worker preamble

`dispatch` writes the brief to the OS temp folder and passes it as the worker's prompt. The preamble is 15 lines (the cap is
15); `ORCH` is the Python path plus the fixed entry `projectops_cli.py orchestra` (a checkout: the
`orchestra_cli.py` path), a worker with its own session is found by it after `claim` (sub-agents keep `--run` and `--agent-id`
on every line), `<…>` is filled by dispatch, and every value is shell-quoted
(role names are letters, digits, `-` and `_` only):

```text
Orchestra run <run>: you are the <role>, your task is <task>. Work in <repo root> (a worktree of it is fine). ORCH below stands for: <python> <entry> orchestra No session id? Add --run <run> --agent-id "$PASEO_AGENT_ID" to the later commands.
1. First command, before anything else: ORCH claim <task> --run <run> --role <role> --agent-id "$PASEO_AGENT_ID" --session "${CODEX_SESSION_ID:-$CLAUDE_CODE_SESSION_ID}" --runtime <runtime> --profile <profile> --model <model>
2. At every step: ORCH heartbeat <task> (renews your lease).
3. When done, write the summary (up to 10 lines) to a file and run: ORCH report <task> --summary-file <file> --path <result file>
4. If you cannot finish, write the reason to a file and run: ORCH fail <task> --reason-file <file> [Orca: after report or fail send Orca's worker_done once, with its task and dispatch ids]
5. Your reply is up to 10 lines plus file paths; anything larger goes into a file, never into the reply.
6. Touch only the task's scope: <scope>. Start no separate agent session; in-process sub-agents are fine.
7. Devices (emulator, simulator, browser) only through pro-launch. A build or test under a lock: ORCH lock run heavy-build -- <command>. A real phone or simulator another task may use: first ORCH lock take device:<serial in lowercase> (go on only when the JSON ok is true; lock_held: ORCH lock wait device:<serial> as a background command; no polling script, never share), release it when done. On a phone: flutter build apk, then pro-launch app install (it refuses a store app); flutter run or adb install only after pro-launch device preflight --device <serial> --package <your build's own id> answers ok. Never overwrite, downgrade or uninstall an app installed from a store: give your build its own package id (flavor or applicationIdSuffix).
8. Never run these commands: <forbid setting, or "none set by the project">.
9. A job with several items or over about 10 minutes: save each item's result under checkpoints/<task>/ as you go, and resume from the last saved item if you are restarted.
10. Messages go only to the lead, through ORCH send ... (kinds and reply rules as above). An urgent message cannot reach you inside a long command: anything over about a minute (CI, actions wait, deploy-status --wait, a build) runs as ORCH wait --for '<command>', then end your turn; it wakes you when done (a sub-agent, or no_wake_way: a background command).
11. Never send an acknowledgement ("got it"). A question for the user goes to the lead (--kind question), who records it with decide add; never edit run files by hand.
12. If you work in a worktree, record it right after claiming: ORCH agent register --parent <lead agent id> --id "$PASEO_AGENT_ID" --kind session --worktree <path>
13. No permission prompt may stop you, so hold these yourself: no force push, reset --hard, checkout . or git clean; delete only what your task created; never print or send secrets or personal data; publish, message, release or buy nothing the order does not ask for; never close a browser or process you did not start; when unsure, report and stop.
14. An OS dialog, permission prompt or app setting in your way: try pro-desktop-control yourself first, say what failed, only then ask, and only for a password, biometrics or a missing Accessibility grant.
```

Then the order (title, kind, scope, verified dependencies, the resume record of a lost worker, the last two failure reasons)
and the skills that fit the kind (`implement`: `pro-init-worktree`; `verify`: `pro-launch`, `pro-agent-test`;
`ops`: `pro-github`, `pro-commit`, `pro-report`). The example above is a Paseo worker. A worker that cannot read an id of
its own before the call returns gets one from dispatch: an in-process sub-agent, and an Orca tab (new or open). A Paseo
worker reads `$PASEO_AGENT_ID`, and every worker in its own session reads its session id (`$CODEX_SESSION_ID` in Codex,
`$CLAUDE_CODE_SESSION_ID` in Claude Code); the session id is what lets the lineage hook find it. Each
runtime adapter names its own variable (`caller_agent_id_env`). Line 12 uses `--kind subagent` for an in-process sub-agent
and `--kind session` for a worker in its own session; the parent is
the lead's agent id (dispatch fills it, or tells the worker to look it up with `whois --role lead`). A takeover after a loss
starts in the recorded worktree.

## Handing a task over

- A worker on this computer gets a one-line prompt that names its brief file; make the call as returned and do not paste
  the brief into it. A worker on another machine gets the text itself.
- `dispatch tN --session <agent id>`: an existing session that knows the subject takes the task. The task is claimed for it
  and the returned send call names a file with only what is new to it.
- A message sent straight to an agent that holds no task of the open run draws one hint from the hook: put the order on
  the ledger with `add` and `dispatch --session`.

## Routing

`route` and `dispatch` decide in code and write the reason to the ledger (`route_reason`):

1. Inline or worker: small and short is `inline`; large is an in-process sub-agent; `--long` or `--needs-other-account` is a separate agent session.
2. Gates before any dispatch (`gated`): free memory below `machine.min_free_mb` for the kind, reported tasks waiting for
   review (`review_backlog`), `max_workers` reached, the lead saving state or handing over.
3. Profile: a configured unlimited profile that serves the kind's tier comes first, without asking usage-guard
   (`config.md` §Unlimited profiles). Otherwise usage-guard rows filtered by `go` for the model > minus the lead reserve (when `reserve.lead` is on) > a
   window that resets within `expiring_first_minutes` and still has `expiring_min_room_percent` of room first > cheapest
   tier that fits the kind > lowest pace.
4. A sub-agent runs on the lead's account, so only its model is chosen.

## Merging parallel work

Implementation workers each work in their own worktree. One `ops` task merges verified tasks into the development branch
in `depends_on` order, one at a time: `git pull --rebase`, build, tests. A rebase conflict fails the `ops` task: the
worker runs `fail` with the conflicting files in the reason (the next attempt's brief carries it). You then add a new
`implement` task that resolves the conflict, and dispatch the merge again once that task is verified.

## Review

The CLI does not measure diffs. Check a small green task yourself and `verify` it when all hold: diff under
`review.light_max_lines` (150) changed lines, tests passing, and no file of a risky class (config, security, data
migration, workflow). Anything else goes to a `review` task on another model or provider than the implementer when one is allowed.

## Retries

`fail` appends the reason, counts an attempt and answers with the advice: 1st failure `retry_same`; from
`retry.other_model_after_failures` (2) `retry_other_model`; from `retry.stop_after_failures` (3) `stop_and_ask`: claim and
dispatch refuse the task (`retries_exhausted`), so ask the user (`decide add --task tN` with the failure summaries) and,
once they answer, add a new task for the changed approach (there is no reset). A lost worker counts as an attempt too. The next
worker's brief carries the last two failure reasons. For `retry_other_model`, `dispatch tN` has no model override yet: edit the
model in the returned `call.input` before you make the call.

## Leases, reaping and checkpoints

- A claim and a registered session carry `lease_until` (`lease_minutes`, 15); `heartbeat` renews both. `report`, `verify`
  and `fail` end the agent's own lease once it holds no other claimed or running task, so a finished worker is never reaped.
  Sub-agents and background jobs recorded by the hook carry no lease: they end with their parent.
- `reap` is two-phase. No answers: it lists each expired agent with its runtime's status call and changes nothing. You make the
  calls and run `reap --observed-file F` with `{"<agent id>": <status answer> | "alive" | "gone" | "unreachable"}`. What the app's own list says wins: archived is `gone`, working is `alive`; a worker on another machine is renewed only by its raw answer. `alive` renews the lease; `unreachable` (its machine did not answer) keeps the task; `gone` marks its
  tasks `interrupted` with a resume record (transcript, found by its session id when none was recorded; worktree, `git diff`
  reference, checkpoint folder) so the next worker
  continues instead of restarting. Live children of a gone parent are adopted by the lead or stopped (`reap.orphans`: `adopt` | `stop`).
- Jobs with several items save each result under `checkpoints/<task-id>/` and resume from the last saved item.

## Lead seat

`roles.lead` holds the holder, the earlier holders and the term (+1 for every new holder). Lead commands and `lead take`
run under one seat lock, so neither happens in the middle of the other.

A lead command needs proof: the caller's agent id or session id (from its environment) is the holder's, or `--term` is the
current term (for a session without any id). Otherwise the answer is `not_lead`, or `not_lead_anymore` for an earlier lead.
A run without a seated lead is not checked.

| Who | Commands |
|---|---|
| Lead only | `lead note`, `lead inbox ack`, `add`, `dispatch`, `verify`, `send --from lead`, `decide answer`, `lead check`, `close`, `reap --observed[-file]`, `machine stop` |
| Lead or the worker concerned | `fail` (the task's own agent), `agent register` (a parent registers its own children) |
| Anyone | `status`, `effective`, `whois`, `route`, `compare`, `metrics`, `decide list`, `decide add`, `claim`, `heartbeat`, `report`, `send` to the lead, `handoff`, `lead take`, `setup`, `machine add/list/check/remove` |

The hook also denies a replaced lead a new agent session and a send to one of the run's agents (Paseo MCP and CLI, Orca CLI).

Forcing out a holder seen within `lease_minutes` (every lead command renews it) needs `--reason`, else `lead_alive`; the
reason is kept in the roster and the answer carries `stop_call` for the replaced lead.

## Notes, inbox and take-over package

`notes.json` (`lead note`) and `inbox.json` are readable by the user only; an entry is short and refused when it looks like
it holds a secret, an address or a phone number. Every worker message to the lead is kept in the inbox, and while the lead
changes (`awaiting_lead`) there is no call: the next lead reads it there. Reading does not close a message, only
`lead inbox ack` does. `lead take` answers with `package`, at most 40 lines made from the files: what waits for the user,
workers, promises and watch-outs, unhandled messages, the next three steps, each with its age.

## When a worker of another app has to be reached

Send, status, stop and (Paseo) start come back as `paseo` / `orca` shell commands to run as they are; a Paseo worker
started this way sits at the top level of the app, and a new Orca worker needs a lead inside Orca.

## Paseo capabilities

`scripts/orchestra/runtimes/paseo_capabilities.json` lists every Paseo tool and command with its class (`built_in`,
`handed_on`, `left_out`); `wired` says whether orchestra already makes that call. `orchestra_cli.py runtime check`
compares it with the installed app and lists what is new or gone; pass the tool names of your session with
`--tools-file` to compare the tools too.

## Lead handoff

Run `lead check` at each lead step. The CLI counts usable profiles and works in one of two modes.

| Mode | When | Handoff point |
|---|---|---|
| single | one usable profile | save point: stop new dispatch, `handoff.md` written, workers reach a checkpoint, then the returned `wait_command` (usage-guard `wait`) sleeps to the reset |
| multi | two or more | the lead passes to the successor under `lead.succession` (`same-model`, `same-provider`, `allow-list`) with the most room; when none has room, `lead.when_exhausted`: `wait` or `downgrade` |

The handoff point is a percent of the five-hour window (`config.md`: per profile, `handoff_at`, or by plan, 95 large and 90 small) or a usage-guard `stop`, because a turn already in
flight cannot be stopped at 100%. A lead whose context is large (`refresh_after.turns` or `.bytes`) hands over to a fresh
session on its own profile the same way (`refresh`), instead of compacting.

| `action` | You do |
|---|---|
| `continue` | Nothing; run `lead check` again at the next step |
| `handoff` / `refresh` | Start a session on `successor` (the runtime's own agent name is in `successor_agent_name`) with `message` as its first prompt, in the permission mode `workers.permissions` asks for (SKILL.md "Worker permissions"), then stop leading; dispatch stays paused until its `lead take` |
| `manual_handoff` | No runtime here can open a session: tell the user to open one on `successor` and give it `message`; the run waits |
| `successor_started` | The watcher already opened the successor: open none, start no worker, stop leading once it takes over |
| `continue` with a `message` | Nobody has at least your room and you are below your handoff point: follow the message (record the handover, have workers save in small units) and keep leading. Dispatch stays open |
| `save_and_wait` | Start no new worker, let workers reach a checkpoint, run `wait_command` in the background, then `lead check` again. Inside Orca the answer also carries `resume_command` (see below) |

The successor's `message` names the repo folder to work in and passes `--run` to every command, so it works from any folder.
The successor runs `lead take` first: it arms a wait for every live worker with a session of its own (`waits_armed`, or
`waits_manual` commands to run when nothing can message the new lead), updates the roster, prints the handoff and the fixed notice for the user, which it
tells the user before anything else: `The lead is now <session> (<profile>).` Sends nothing back to the old lead.
`status` (or `status --run <run>` from another folder) shows the current lead. If `lead check` cannot run (usage-guard down) while dispatch is paused,
**Codex started by a schedule.** Trust the projectops-extras hooks once before relying on it (`/hooks` in Codex): an untrusted or
changed hook stops the run at the "Hooks need review" screen and the prompt never runs.

**Waking the lead after the reset (Orca).** `wait_command` only helps while the session is alive. When the lead runs inside an Orca
terminal, `lead check` also returns `resume_command`: an `orca automations create` call the lead may run to arm a schedule. Every 5
minutes its precheck runs `usage-guard check --profile <wait profile> --exit-code` (exit 0 only on `go`, 3 otherwise; a skipped run
shows as `skipped_precheck` in `orca automations runs --id <id>`). The first `go` starts a run that lifts the pause with `lead resume`,
runs `lead check` and removes the schedule itself. The CLI never arms it for you (it starts nothing by design), and the schedule keeps
running until it is removed, so tell the user when you arm it and remove it with `orca automations remove <id>` if the run ends first.
Measured on Orca 1.4 (Windows): the scheduler starts a run about one minute after the cron tick, and the precheck itself takes under a second, so the wake-up comes at most about 6 minutes after the reset. `wait_command` is faster (the reset plus 30 s) but needs the session to stay alive.
The precheck is one command line run by Orca's shell: a Python path with spaces needs quoting that the shell accepts. Outside Orca
(Claude Code, Paseo) no `resume_command` is returned; the same idea needs that runtime's own scheduler.

`lead resume` ends the pause (the lead any time, anyone after the recorded wait time). `lead take --force` takes over when
the lead is gone.

## Stop

`stop <task>` / `stop --agent <id>` / `stop --all` reaches the worker, the agents the roster or Paseo shows under it,
and their jobs. Order: flag (the hook lets a stopped agent only save and report) > sessions ended deepest first (Paseo:
`stop` then `archive`; Orca: `worker-stop` for a supervised worker, a terminal tab is never closed) > `git status` and
unpushed commits written down, nothing committed > recorded job groups and processes whose environment names a stopped
agent > check. `still_running` and `unknown` are never reported as stopped. `resume` lowers the flag; a `send` brings an
archived Paseo worker back in the same conversation.

Limits: an in-process sub-agent cannot be ended alone, only its session; without the hook the flag is cooperative;
a `nohup` process of an OS binary (`sh`, `sleep`) hides its environment on macOS and is not found; Orca sessions are not
listed, so their git state is not read and they stay `unknown`.
