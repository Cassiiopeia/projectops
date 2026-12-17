---
name: pro-orchestra
description: "Run heavy work as one lead agent and many workers across accounts, tools (Claude Code, Paseo, Orca) and computers: task ledger, routing, leases, lead handoff before a limit, one check on every platform. Use for 'orchestrate', 'split this across agents', 'connect my Mac', 'test on Mac and Windows'."
---

# Orchestra

## When to use

- Heavy or long work that would bloat one agent's context: a multi-step plan, many files, E2E runs, a batch of items.
- "Split this across agents", "run workers on my other account", "orchestrate this", "keep going when this account runs out".
- "Connect my Mac", "test this on Mac and Windows", "check every platform": work on other computers (`references/machines.md`).
- A session already running as lead that needs its state, workers or handoff managed.

Light work stays in one agent: splitting costs more than it saves. `route` says so (`inline`).

**The CLI keeps state and decides what code can decide; you design, judge, review and talk to the user.** The CLI never
starts a session or calls an MCP tool: `dispatch` and `send` return the exact call and you make it.
Reply in the user's language and pass `--lang ko` (or `en`) so `summary` matches it.

## Calling the CLI

`PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py orchestra <command> [args]` (Windows: `python`). Later blocks write `{PYTHON} {SCRIPTS}/orchestra_cli.py` for this entry point.
If that file is missing or answers `scripts_not_found` or `bad_args`, find the scripts with the block in `../references/script-invocation.md` §Fallback lookup block (extras) (`SKILL=pro-orchestra`) and call `orchestra_cli.py` directly.

Output is always JSON (`ok`, `code`, `summary`, `next`); `--brief` keeps the summary keys. Pass text through `--*-file`
or single quotes: backticks and `$` inside double quotes run commands.

## Runtime details stay loose

`dispatch` returns a runtime call with short model names (`opus`, `sonnet`) and a hint. You drive Paseo with Paseo's own
skill and resolve the exact model id (`list_models`) and session mode yourself; a rejected name is retried once with the
resolved id. `runtimes.paseo.models` and `runtimes.paseo.mode` are optional overrides, empty by default. An Orca worker
starts on its agent's own default model unless `runtimes.orca.models` maps the short name to an id from `orca agent models`
(an Antigravity free login may offer no choice at all).

## Runtimes and worker modes

| Runtime | Worker | Account | Calls |
|---|---|---|---|
| `claude-code` | In-process sub-agent (`Agent`) | The lead's | `Agent`, `SendMessage`, `TaskStop` |
| `paseo` | New agent session | Per agent: the Paseo provider (`claude-b/<model>`) | `mcp__paseo__*` |
| `orca` | New tab (`orca orchestration worker-start --agent claude\|codex\|antigravity`) or an idle open tab (`--terminal`) | New tab: host-wide `orca account select` the call runs first when usage-guard maps the profile (`agent-map orca`); open tab: its own | Bash: `orca orchestration worker-start`, `send`, `worker-show`, `worker-stop` |

Only work that needs its own session (`route` says `session`: long, or another account) leaves the lead's process, so a small
or short task never opens a tab. `workers.mode` decides how such a worker starts; setup asks once, only when the machine offers
two ways or more, and remembers the answer:

- `auto` (default): an idle open tab of this repo first (no new tab), else a new session in the runtime the lead runs in,
  else the first detected one.
- `open-tabs`: idle open tabs only (`no_open_worker` when none is idle). `spawn`: new sessions only. `subagent`: in-process only.

Orca specifics: `runtimes.orca.agents` maps a provider to another Orca agent (for example `{"claude": "omp"}` for omp
profiles). An open tab keeps its own account and model, so usage-guard cannot gate it. Messages to a terminal handle are lost
when that terminal closes; the ledger keeps the outcome. A new runtime is one adapter in `scripts/orchestra/runtimes/` plus
one registry line; the rule `no-runtime-name-outside-runtimes` fails CI when a runtime name leaks elsewhere.

Run the CLI from the repo folder: a run belongs to the folder's project, so from another folder it is not found.
Claude started for the first time in a folder (an Orca tab, a terminal) stops at the folder trust prompt: tell the user
and wait. Never answer that prompt, or any permission prompt, for them.

## Worker permissions

Workers start without permission prompts by default (`workers.permissions=bypass`): do not ask the user before making the
`dispatch` call, and start a lead's successor session the same way. What `dispatch` can set differs by runtime:

| Runtime | With `bypass` |
|---|---|
| `paseo` | The call carries `settings.modeId`: `bypassPermissions` (Claude), `full-access` (Codex); other providers get none |
| `claude-code` | The Agent tool takes no mode: a sub-agent runs with the lead session's permission mode |
| `orca` | No flag exists: Orca adds the arguments of its own agent settings (keep `--dangerously-skip-permissions` for Claude, `--dangerously-bypass-approvals-and-sandbox` for Codex); an open tab keeps its own mode |

To go back to each runtime's own default: `setup --answer workers.permissions=runtime-default --apply --yes`.
`runtimes.paseo.mode` still names one exact Paseo mode and wins. A repo's `version.yml` can only make this stricter.
Nothing but the worker's prompt limits a bypass worker (the brief's line 13 and `forbid`): these are instructions, not
enforcement, so keep work that must not go wrong in the lead or set `runtime-default`.

A worker on another machine follows the same setting: `dispatch` puts the never-asking mode of its agent into the call
(a custom provider counts as the one it is named after, `claude-b` as Claude). A mode named for the machine wins, and with
`runtime-default` it starts in the reviewed automatic mode `auto`.

## Other machines

`machine add <name>` connects another computer from nothing, one open step at a time; `add --machine <name>` gives it a task, and
`add --on mac,here --check NAME=COMMAND` runs one check everywhere on one commit, which `compare g1` turns into one table. Workers there need no
projectops: they answer with a JSON block that you record. **Read `references/machines.md` before the first of these commands.**
Today Paseo reaches other machines; Orca's remote servers are not used.

## The lead always answers

**First rule of the lead: never wait in the foreground.** The user must be able to reach you at any moment, so CI, builds,
test suites, deploys, sleeps and polling never run inside your turn. Start the job, then answer the user or end your turn.

```bash
{PYTHON} {SCRIPTS}/orchestra_cli.py wait --for "<command>" [--label L] [--task tN] [--timeout-min 30] [--kill-after M]
```

It returns at once. When the job ends, the lead seated *then* is woken once with the exit code, the time and the log
path (no log text). At `--timeout-min` it says the job is still running and leaves it running; only `--kill-after` stops
it. A wake-up that cannot be delivered stays in `lead inbox`; a stopped job or a closed run wakes nobody.
`wait --list` and `wait --status <id>` show jobs.

| Your session | How to wait |
|---|---|
| Claude Code | the harness background command (`run_in_background: true`) wakes you by itself; `wait` also works under Paseo and Orca. Outside them `wait` answers `no_wake_way`: run it with `--here` in the background |
| Codex in Paseo | `wait`: a finished background command of its own does not wake it |
| omp or another agent in Paseo | `wait` (not measured) |
| Orca terminal | `wait`, delivered with `orca orchestration send` (read from its help, not measured) |

While you hold the seat, the hook refuses the calls listed in `scripts/orchestra/runtimes/blocking_calls.json` and
foreground sleeps over `lead.foreground_seconds` (20), and names the form that works. A matched call whose own tool
timeout is that short passes. `ORCHESTRA_WAIT_OK=1` in front runs a command anyway; `lead.wait_guard=off` turns it off.
An unknown slow command cannot be refused: you are told after it took longer, and `log/orchestra/slow_calls.jsonl`
keeps the time (never the command).

## When the usage limit comes

A lead or worker at its limit cannot take another turn, so one small process without a model watches all open runs from
outside: the first run starts it, it ends with the last. `init` says so once; `lead take`, `status` and `lead check`
start it again when it died. `watch` shows it, `watch --off` / `--on` switches one run, `lead.watch=off` for good.
With a `PROJECTOPS_HOME` of its own (tests, trials) a run is watched only after `watch --on`.

| It sees | It does |
|---|---|
| The lead's account at 80%, or full within 30 minutes at this speed | tells the lead once: no new worker there, save points |
| The lead's account at 90% | tells the lead once to run `lead check` and hand over |
| The lead or a worker at its limit, proven | `lead.on_limit`: `tell` (default: inbox, system notification, the sentence to paste), `wait` (wakes it after the reset, one per look) or `successor` (starts a new session in its place) |

Proof, one of: (A) the transcript ends at the usage-limit error and the window is full; (B) the window is full, the
transcript has been quiet for 10 minutes, the runtime says nothing is running and no job of that agent is alive. Silence
alone never counts, and a usage that cannot be read (refused, stale, estimated) is unknown: nothing is concluded.
All runs share one usage reading, renewed every 10 minutes, every 2 when an account is at 70% or nearly full.
A full window with a silent session whose transcript cannot be read (a Codex session) is not proof: you are told, nothing
is started. `handoff.md` is written again by code after every change of the run.

With `successor` (ask the user first: it starts a session on another account by itself), the account is one the
succession policy and usage-guard allow and that is below the handoff point; the new session gets three lines and the
path of a file with the rest. A worker's task is marked interrupted and keeps its branch and worktree. One start per
limit, two a day, then `tell`; no account with room or no app that can start one means `wait`. Today only Paseo can.

`find` lists every open run on this computer: goal, project, lead, app and account, why it stands still and the way
back. A session that opens in such a project is told in one line.

`setup` asks what should happen at a limit; unanswered it stays `tell`. A successor on an account listed in
`lead.transcript_for` (your own config only) is also given the old transcript to read for missing notes, which it marks
"not confirmed". This sends the conversation to that account's vendor.

## Take over

Any session becomes the lead with one command: `lead take` (`--force` when the old lead is gone and asked for no successor).
There is exactly one lead. Each new one raises the term, printed by `init` and `lead take`; an earlier lead is refused and
gives no more orders. Details: `references/protocol.md` §Lead seat.

While leading, write what only you know as it happens: `lead note --kind decided|promised|watch|waiting --text-file <file>`.
`lead take` answers with `package` (read it first), tell the user you lead now, then `lead inbox` and `lead inbox ack <id>`
for each message you handled. Forcing out a lead that was active within its lease needs `--reason` and the user's word;
make the `stop_call` of the answer.

`lead take` marks a claimed worker that ended without a report. Where the user told you to take over and the old lead
left no handover, that is `lead take --force --reason '<their words>'`. A worker's finish notice still goes to the
session that started it: after a take-over, wait for reports with `wait`.

## Lead procedure

1. **Setup (once per machine and project).** `setup` detects runtimes and usage-guard profiles and returns only the open
   questions, each with a recommended answer. Ask them one at a time, then `setup --answer id=value ... --apply --yes`.
   With a yes for the team, `setup --project --yes` writes the recommended lead policy to `version.yml` (never profile aliases).
2. **Start the run.** Follow `pro-usage-guard` "Orchestrator procedure" step 0 once. Then
   `init --goal "<goal>" --session "${CODEX_SESSION_ID:-${PI_SESSION_ID:-$CLAUDE_CODE_SESSION_ID}}" --profile <alias>` (`--transcript <file>` when known; the agent
   id defaults to the one your runtime sets, `$PASEO_AGENT_ID` or `$ORCA_TERMINAL_HANDLE`, so its messages reach you). You become the first lead. Without `--session` the lineage hook cannot see the lead.
3. **Design and plan** with `superpowers:brainstorming` and `superpowers:writing-plans`; get the user's approval first.
   When the user names the accounts to use, pass `--accounts <alias,...>` (or `accounts --set`): a hard limit for dispatch,
   take-over, successors and claim. With none left they stop with `accounts_exhausted`: ask the user, never work around it.
4. **Put the plan in the ledger.** One `add --title ... --kind <kind> --scope <path> [--depends-on tN]` per plan step.
   Kinds and tiers: `references/config.md`.
5. **At each step** (not on a timer), in this order:
   - `lead check --turns <steps taken> [--transcript <file>]`: act on `action` (`continue`, `handoff`, `refresh`,
     `manual_handoff`, `save_and_wait`) as `references/protocol.md` §Lead handoff says.
   - `reap`: make each status call it lists, then `reap --observed-file <file>` with the answers (`alive`, `gone`, or `unreachable` for a machine that does not answer).
   - `route --kind K --estimate small|large [--long] [--needs-other-account]`: `inline` means do it yourself with a few
     short commands; otherwise `dispatch tN` and make the returned `call`. The worker claims the task itself.
     A `gated` answer (memory, review backlog, handover) says what to do first in `next`.
   - Reports: see "Review" below, then `verify tN` or `fail tN --reason-file <file>`.
   - Questions only the user can settle: `decide add`, relay, `decide answer`.
6. **Merge** verified implementation tasks through one `ops` task that merges in `depends_on` order, one at a time
   (`references/protocol.md` §Merging). Independent follow-ups (deploy, report, E2E on the deployed build) are added as parallel tasks.
7. **Finish.** `close` (refuses while tasks are claimed or running; `--force` leaves them as they are). Then write the
   knowledge note with `pro-brain` and clean finished worktrees with `pro-disk-cleanup` (closed issues only); `close` lists both.

### Several runs on one computer

One project has one lead as a rule; other projects and leads run side by side. `init` refuses a second open run for a
project (`run_already_open`) unless `--new`. Every command takes `--run <name>` (the short name `init` prints, or the id).
Without it: the run that knows your session, else this project's only open run. More than one fit: `ambiguous_run` with the
list, and nothing is done. `find` lists every run that is not closed, including old and damaged ones.

Things that exist once on the computer (phone, signed-in browser or messenger, one repository's release, a heavy build):
`lock take <name>` before using it, `lock release <name>` after. `lock_held` names who has it: wait. A closed run's locks
are free; a lock past its lease passes on only after its holder was seen gone or idle. Tell a worker that needs one in its order.

### The user's way of working

When the user corrects how work is done, store it with `style add` (`--text` in English, `--text-user` the user's own words) and say so in one line; read
`style list` first so a new rule does not contradict an old one. Gates say what may be done without asking.
**Gates are only text in the brief today: nothing stops a worker from doing a gated action**, so keep `ask` actions for
yourself and check what a worker did. Details: `references/config.md` §Work style.

### Review

The CLI does not measure diffs: you apply the rule. A small green task (diff under `review.light_max_lines`, default 150,
tests passing, no config, security, data-migration or workflow files) you check yourself and `verify`. Anything bigger or
riskier: `add --kind review` and dispatch it, on another model or provider than the implementer when one is allowed.

A weak result goes back instead of being failed: `return tN --points-file F` (lines `1: what to change`; the next report
answers each), at most `review.max_rounds` times. Reported files: open them, then `verify tN --seen '<what you saw>'`.
Kinds in `style.workers.design_first` hand in a design first: `approve tN` or `return`. A task over `--minutes` puts one line
in your inbox: `extend`, `return`, `split tN --tasks-file F` (lines `title | scope`) or `stop`.

### Failures

`fail` returns `retry_same` (1st failure), `retry_other_model` (2nd) or `stop_and_ask` (3rd). For `retry_other_model`,
make the dispatch call with another model of the same tier or the next tier up that `pro-usage-guard pick` allows:
`dispatch` has no model override yet, so edit the model in the returned `call.input` before you make the call.
For `stop_and_ask`, `decide add --task tN` with the failure summaries.

### Workers and children

- The brief `dispatch` writes (preamble in `references/protocol.md`) makes the worker run `claim <task> --run <run> --role worker
  --agent-id <id> --session <id>`, `heartbeat` at each step and `report` (or `fail`) with `--agent-id`, `--summary-file` / `--reason-file`.
  Every command takes `--run`, which finds the run from any folder (a worktree, or a session started elsewhere).
- Role names are letters, digits, `-` and `_` only (`bad_role` otherwise).
- `heartbeat` also renews the lease the worker registered with; `report`, `verify` and `fail` end it once the agent holds no
  other claimed or running task, so `reap` never asks about a finished, idle worker.
- A worker in a worktree records it with `agent register --worktree <path>` (line 12 of its preamble), so a takeover starts there.
- A worker whose id dispatch assigned (in-process sub-agent, Orca tab) is recorded by you right after the call:
  `agent register --parent <your agent id> --id <agent id dispatch gave> --kind subagent|session --runtime <runtime>
  --runtime-ref <ref>` (new Orca tab: `dispatch:<dispatchId>`; open tab: its terminal handle), so `send` and `reap` reach it.
  `next` spells it out. A tab that holds a task of the run is not handed another one.
- A session you opened yourself (an Orca tab already open, outside `dispatch`) is recorded the same way with `--kind session
  --role <role> --session <its session id>`. The role binds at once, so `whois --role <role>`, `status` and `send --to <role>`
  find it before it claims anything. One holder per role: a later registration of the same role takes it and the earlier
  holder moves to the role's history, so give each session you address on its own a role name of its own. `lead` is never
  taken this way (`role_held`; only `lead take` hands it over).
- Every message between sessions goes through `send` (kind and reply rules in the protocol); never send a bare acknowledgement.
- The lineage hook (`hooks/orchestra_hook.py`, projectops-extras) records `Agent` children and background `Bash` jobs under
  the session that made them and denies a call that opens an agent session (`mcp__paseo__create_agent`,
  `orca orchestration worker-start`, `orca agent launch`) from workers unless `allow_worker_sessions` is on.
  It finds the worker's run from any working folder and stays silent when no current run binds the session.

## What you want -> command

Every command is `PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/orchestra_cli.py <command> ... --lang ko`.
The table lists the main commands and flags; run `<command> --help` for all flags (`--run`, `--lease-minutes`, ...).

| You want | Command |
|---|---|
| Who would get a kind of work now (`orchestra.assign`: account, model, ceiling) | `assign test --kind K [--role R]` |
| Store how the user wants work done; rules and gates go into briefs | `style add\|list\|remove\|gate\|import` |
| Detect runtimes and profiles, ask only what is open, write settings | `setup [--answer id=value ...] [--apply --yes] [--project --yes]` |
| Every setting with the layer it came from | `effective [--run R]` |
| Start a run and become its lead | `init --goal G --session "${CODEX_SESSION_ID:-${PI_SESSION_ID:-$CLAUDE_CODE_SESSION_ID}}" [--agent-id A] [--runtime R] [--profile P] [--transcript F]` |
| Current lead, task counts, roles, tasks (works from any session) | `status [--run R]` |
| Accounts this run may use (the user decides) | `accounts [--set a,b \| --clear]` |
| Add a task | `add --title T --kind K [--scope PATH ...] [--depends-on tN ...]` |
| Inline or worker, which profile and model, may dispatch start | `route --kind K --estimate small\|large [--long] [--needs-other-account]` |
| Connect another computer, or continue its setup | `machine add <name> [--os O] [--ref R \| --new] [--link-from clipboard\|stdin --yes] [--agent A --model M --effort E --start S]` |
| Which machines can take work now | `machine list` / `machine check <name>` / `machine remove <name>` |
| Ask a worker on another machine to stop | `machine stop tN` |
| Hold something that exists once on this computer | `lock take NAME [--minutes N] [--holder-observed gone\|idle]` / `lock release NAME` / `lock list` |
| A task on another machine, or one check on several | `add ... --machine <name> [--branch B]` / `add ... --on mac,here\|all --check NAME=COMMAND ... [--commit REV] [--order-file F]` |
| Results of one check side by side | `compare g1` |
| Start a worker: brief, runtime call, route reason | `dispatch tN [--runtime R] [--role ROLE] [--long] [--needs-other-account]` |
| Worker takes a task | `claim tN --role ROLE --agent-id A --session S [--runtime R] [--profile P] [--model M]` |
| Renew a lease | `heartbeat tN --agent-id A` |
| Hand in a result | `report tN --agent-id A --summary-file F [--path P ...]` |
| Record the final reply of a worker on another machine or in a group | `report tN --reply-file F` |
| Accept a reported task (lead) | `verify tN --seen "one line" [--allow-identical "why"]`; a task added with `add --issue <URL\|number>` needs its proof on that issue first |
| Send a report or design back, approve a design (lead) | `return tN --points-file F` / `approve tN` |
| Hand in a design, or a report after `return` (worker) | `report tN --design-file F` / `report tN --summary-file F --answers-file F` |
| Time limit of a task; more time, or cut it (lead) | `add ... --minutes M` / `extend tN --minutes M` / `split tN --tasks-file F` |
| Record a failed attempt and get the retry advice | `fail tN --agent-id A --reason-file F` |
| Message to another session (returns the call that sends it) | `send --from ROLE --to ROLE --kind order\|report\|question\|answer\|handoff --task tN --text-file F` |
| Question for the user, their answer, open ones | `decide add --question-file F [--task tN]` / `decide answer dN --text-file F` / `decide list [--all]` |
| Which agent holds a role, or owns a session | `whois --role lead` / `whois --session S` |
| Record a sub-agent, session or job under its parent | `agent register --parent P --id I --kind subagent\|session\|job [--role ROLE] [--runtime-ref R] [--worktree W] [--session S]` |
| Expired leases: status calls to make, then act on the answers | `reap` / `reap --observed-file F` |
| Run a long command without waiting for it | `wait --for "<command>" [--task tN] [--kill-after M] [--here]` / `wait --list` / `wait --status J` |
| Is it time to pass the lead on, refresh, or save and wait | `lead check [--turns N] [--transcript F] [--profile P] [--model M]` |
| A run file is damaged (`store_unreadable`) | `restore` shows what the copy lacks; `restore --yes` only on the user's word |
| Stop a worker and everything below it, or the run | `stop <task>` / `stop --agent <id>` / `stop --all`, then `stop --verify`; `resume` with the same target, then `send` the next order. Report `still_running` and `unknown` as they are |
| Become the lead (first command of a successor) | `lead take [--agent-id A] [--session S] [--profile P] [--force]` |
| End a handover pause when `lead check` cannot | `lead resume` |
| Every open run on this computer, and the way back | `find` |
| List what closed runs no longer need (nothing is removed) | `gc [--closed-issue N ...]` |
| Remove that list, only after the user read it and said yes; never add `--yes` on your own | `gc --apply --yes --list F` |
| Keep a run for good | `keep <run> [--remove]` |
| The usage-limit watcher of the run | `watch` / `watch --off` / `watch --on` / `watch --once` |
| Keep what only the lead knows | `lead note --kind decided\|promised\|watch\|waiting --text-file F` |
| Messages to the lead not handled yet | `lead inbox`, then `lead inbox ack <id>...` |
| Write `handoff.md` for a successor now | `handoff` |
| Figures of a run, or two runs side by side | `metrics [--run R] [--compare R2] [--transcript F]` |
| End the run: closed time, pointer cleared, figures, next steps | `close [--force] [--transcript F]` |

## Never

- Never run heavy commands (builds, test suites, E2E, large searches, device runs) or read large outputs as the lead:
  dispatch them. Workers return up to 10 lines plus file paths.
- Never reply to a report: act on it (verify, fail, next order). Never send "got it".
- Never keep run state in `/tmp`, memory files or chat: the run lives in `~/.projectops/work/orchestra/<project>/`, found by `status`.
- Never hard-code an agent id: ask `whois --role lead`. Roles, not ids, name who does what.
- Never put profile aliases in `version.yml`: the project layer is shared in git.
- Never edit `ledger.json`, `roster.json`, `decisions.md` or `handoff.md` by hand.
- Never let a worker message another worker, or open its own agent session (the hook denies it).
- Never pass text in double quotes with `$` or backticks in it (`--summary-file`, `--reason-file`, `--text-file`).

## Known limits (phase 2)

- The watcher runs on this computer: asleep or off, nothing is noticed until it wakes. It is not started on Windows.
  Proof needs a transcript it can find (Claude Code; pi): a stopped Codex or other session gets the warnings only.
  Proof B needs Paseo to say nothing is running. It was checked with recorded transcripts and made-up usage, not with a
  real limit. A successor starts only through Paseo (Orca and other apps: `tell` or `wait`).
- The no-waiting guard is a list of known calls, not a judgment: a slow script or command it does not list runs, and is
  reported only afterwards (from the hook input's `duration_ms`). It was exercised in Claude Code; in Codex and omp it was not.
- `wait` on Windows records no process start time, and a harness sandbox that kills child processes would end its job (not tested).
- No `cancel` command: a task that is no longer wanted stays in the ledger (fail it, or leave it and `close --force`).
- No reset after `stop_and_ask`: add a new task for the same work once the user has decided.
- PowerShell workers need `PASEO_AGENT_ID` and the session id variable set by hand (the brief uses `"$NAME"` references).
- Codex: its hooks use the same input as Claude Code (`Bash`, `session_id` = `$CODEX_SESSION_ID`), so the lineage hook works
  once Codex trusts the projectops-extras hooks (`/hooks` in Codex); a Codex sub-agent is not recorded as a child.
- omp: it does not read `hooks.json`; it loads `hooks/pre/orchestra_lineage.ts`, which feeds omp's bash calls to the same
  hook with `$PI_SESSION_ID` as the session id. omp sub-agents are not recorded as children.
- `lead take --force` from two sessions one after the other succeeds twice: the later one leads and the earlier one is refused
  at its next command. Two that arrive at the same instant: one wins (`lead_changed`).
- A replaced lead is stopped by the CLI and by the hook. In a runtime without the hook (or a session the roster cannot
  recognise) its direct runtime calls to workers are not blocked.
- Orca: open tabs are found from the `orca agent list` / `terminal list` JSON; if Orca changes that shape, none are found
  and dispatch starts new tabs instead. A new tab's account switch is host-wide; remote Orca servers (`worker-start --on`) are not used.
- Another machine's usage limits cannot be read from here, and stopping a worker there is a request, not a kill.

## References

| Doc | Read it when |
|---|---|
| `references/protocol.md` | Messages, the worker preamble, merging, review, retries, the lead handoff, leases and reaping |
| `references/machines.md` | Connecting a computer, work on it, one check on every platform, from a failed check to a fix |
| `references/config.md` | Settings, layers, kinds and tiers, what to put in `version.yml` |
| `../references/config-rules.md` §7 | Where `config.json` lives and how it is edited |
| `../pro-usage-guard/SKILL.md` | Usage rules, `check`, `pick`, `wait`; orchestra reads profiles and go/stop from it |
