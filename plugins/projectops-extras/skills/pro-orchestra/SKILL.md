---
name: pro-orchestra
description: "Run heavy work as one lead agent and many workers across accounts, tools (Claude Code, Paseo, Orca) and computers: task ledger, routing, leases, lead handoff before a limit, one check on every platform. Use for 'orchestrate', 'split this across agents', 'connect my Mac', 'test on Mac and Windows'."
---

# Orchestra

Heavy or long work that would bloat one agent's context: split it across a lead and workers, also on other accounts and computers. Light work stays in one agent: `route` says so (`inline`).

**The CLI keeps state and decides what code can decide; you design, judge, review and talk to the user.** It never starts a session or calls an MCP tool: `dispatch` and `send` return the exact call and you make it. Reply in the user's language and pass `--lang ko` (or `en`) so `summary` matches it.

## Rules that always apply

- **Never answer a permission or folder-trust prompt for the user** (Claude started for the first time in a folder, an Orca tab, a terminal): tell them and wait.
- **A scheduled or started Codex run needs its hooks trusted first** (`/hooks` in Codex), else it stops at "Hooks need review".
- **Never wait in the foreground.** CI, builds, test suites, deploys, sleeps and polling never run inside your turn: `wait --for "<command>"` returns at once and wakes the lead when the job ends (`wait --worker tN` for one worker). Before the first one read `references/waiting.md`. In omp (also under Orca), close your own todo items before you end your turn to wait: open ones bring back incomplete-todo reminders.
- **Workers start without permission prompts by default** (`workers.permissions=bypass`): do not ask before the `dispatch` call. Only the worker's prompt limits such a worker, which is an instruction, not enforcement: keep work that must not go wrong in the lead, or set `runtime-default` (`references/runtimes.md`).
- Never run heavy commands (builds, test suites, E2E, large searches, device runs) or read large outputs as the lead: dispatch them. Workers return up to 10 lines plus file paths.
- Never reply to a report: act on it (verify, fail, next order). Never send "got it".
- Never keep run state in `/tmp`, memory files or chat: it lives in `~/.projectops/work/orchestra/<project>/`, found by `status`. Never edit `ledger.json`, `roster.json`, `decisions.md` or `handoff.md` by hand.
- Never hard-code an agent id: ask `whois --role lead`. Never put profile aliases in `version.yml` (shared in git).
- Never let a worker message another worker or open its own agent session (the hook denies it).
- Never pass text in double quotes with `$` or backticks (`--summary-file`, `--reason-file`, `--text-file`): use files or single quotes.
- Gates are only text in the brief: nothing stops a worker from a gated action. Keep `ask` actions for yourself and check what a worker did.
- A `PROJECTOPS_HOME` of its own (tests, trials) is watched only after `watch --on`.

## Calling the CLI

`PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py orchestra <command> [args]` (Windows: `python`); below `{PYTHON} {SCRIPTS}/orchestra_cli.py`. If that file is missing or answers `scripts_not_found` or `bad_args`, use the block in `../references/script-invocation.md` §Fallback lookup block (extras) (`SKILL=pro-orchestra`). Run it from the repo folder: a run belongs to the folder's project. Output is JSON (`ok`, `code`, `summary`, `next`); `--brief` keeps the summary keys; `<command> --help` lists every flag.

## Lead procedure

1. **Setup (once per machine and project).** `setup` detects runtimes, usage-guard profiles and omp or pi custom models, and returns only the open questions, each with a recommended answer. Ask them one at a time, then `setup --answer id=value ... --apply --yes`. With a yes for the team, `setup --project --yes` writes the recommended lead policy to `version.yml`. A model with no subscription quota (self-hosted, company gateway) becomes an unlimited profile that takes its tiers' work first (`references/config.md`).
2. **Start the run.** Follow `pro-usage-guard` "Orchestrator procedure" step 0 once. Then `init --goal "<goal>" --session "${CODEX_SESSION_ID:-${PI_SESSION_ID:-$CLAUDE_CODE_SESSION_ID}}" --profile <alias>` (`--transcript <file>` when known; the agent id defaults to `$PASEO_AGENT_ID` or `$ORCA_TERMINAL_HANDLE`; `--repo <path>` when you run from another folder than the repository, such as an Orca bot folder). You become the first lead; without `--session` the lineage hook cannot see you.
3. **Design and plan** with `superpowers:brainstorming` and `superpowers:writing-plans`; get the user's approval first. When the user names the accounts, pass `--accounts <alias,...>` (or `accounts --set`, which also takes a saved machine name): a hard limit for dispatch, take-over, successors and claim. With none left they stop with `accounts_exhausted`: ask the user, never work around it.
4. **Put the plan in the ledger.** One `add --title ... --kind <kind> --scope <path> [--depends-on tN]` per step. Kinds and tiers: `references/config.md`.
   `add ... --flow deploy-first|hackathon --issue N` adds the follow-up steps (merge, release, test build, E2E, proof); steps with a command in `flow_commands` run by themselves and wake you only on failure or when a worker is needed: `references/flows.md`.
5. **At each step** (not on a timer), in this order:
   - `lead check --turns <steps taken> [--transcript <file>]`: act on `action` (`continue`, `handoff`, `refresh`, `manual_handoff`, `successor_started`, `save_and_wait`) as `references/protocol.md` §Lead handoff says.
   - `reap`: make each status call it lists, then `reap --observed-file <file>` with the raw answers (`unreachable` for a silent machine).
   - `route --kind K --estimate small|large [--long] [--needs-other-account]`: `inline` means do it yourself with a few short commands; otherwise `dispatch tN` (or `dispatch t1 t2 ...`, every call at once) and make the returned `call` as returned (a local worker's prompt only names its brief file: never paste the brief). The worker claims the task itself. `dispatch tN --session <agent id>` gives the task to an existing session instead (claimed for it; make the returned send call). A `gated` answer says what to do first in `next`.
   - Reports: apply the review rule below, then `verify tN` or `fail tN --reason-file <file>`.
   - Questions only the user can settle: `decide add`, relay, `decide answer`.
6. **Merge** verified implementation tasks through one `ops` task that merges in `depends_on` order, one at a time (`references/protocol.md` §Merging). Independent follow-ups (deploy, report, E2E on the deployed build) are parallel tasks.
7. **Finish.** `close` (refuses while tasks are claimed or running; `--force` leaves them as they are). Then write the knowledge note with `pro-brain` and clean finished worktrees with `pro-disk-cleanup` (closed issues only); `close` lists both.

**Pace.** `lead check` says when an account fills up before its reset at the current pace and how many tasks wait per lock: start fewer workers, or ones that need none of those locks.

**Review.** Before accepting “done”, “safe” or “no impact”, independently re-measure the key claim. Check the port owner with `lsof`, compare the expected hash with the downloaded asset, or inspect the failed job log for the first error. Record the command and observation with `verify tN --seen`. For each numbered return point give the defect, evidence and acceptance condition. See `rules caught` for the run's corrections.

**Run policy.** Before direct Paseo or Orca MCP dispatch, check the lead seat. If absent, warn that work will be untracked and offer to take the seat and register existing agents. Capture each owner work request with `add` and a pro-github issue linked to the umbrella. Include the issue URL in the task order.
- Record a delegated decision with `decide add --decided-by lead --question 'decision' --reason 'evidence'`. For owner choices use `decide add --question 'one question and recommendation'`. Only relay `decide digest`.
- Set common instructions with `rules add --text-file FILE`. For active workers use `rules resend`, execute every returned call and inspect skips. Cap worker models with `setup --answer workers.max_model=<haiku|sonnet|opus|exact model ID|unset> --apply --yes`. Unknown models and unidentifiable idle tabs cannot bypass the cap.
- For remote Paseo without a saved start, execute the workspace lookup returned by dispatch. Repeat dispatch with `--workspaces-file FILE` containing its JSON list. Register the exact remote project directory with `machine add --repo` if ambiguous. After a network failure confirm the worker is gone through `reap`, then redispatch interrupted tasks within the retry budget. The new brief includes the latest `heartbeat --step` instruction. Never restart solely on an unreachable host.

**Review size.** A small green task (diff under `review.light_max_lines`, default 150, tests passing, no config, security, data-migration or workflow files): check it yourself and `verify`. Anything bigger or riskier: `add --kind review --depends-on tN` and dispatch it on another model or provider than the implementer; it can start once tN is reported, so verify tN after the review. A weak result goes back (also a verified task, until work that builds on it has started): `return tN --points-file F`, at most `review.max_rounds` times. Reported files: open them, then `verify tN --seen '<what you saw>'`.

**Failures.** `fail` returns `retry_same` (1st), `retry_other_model` (2nd: edit the model in the returned `call.input` to another of the same tier or the next tier up that `pro-usage-guard pick` allows) or `stop_and_ask` (3rd: `decide add --task tN` with the failure summaries).

## Take over

To pass the lead on yourself, `handover` (`--dry-run` first) does it in one command. Any session becomes the lead with `lead take` (`--force` when the old lead is gone and asked for no successor). There is exactly one lead; each new one raises the term and an earlier lead is refused. `lead take` answers with `package`: read it first, tell the user you lead now, then `lead inbox` and `lead inbox ack <id>` for each message handled. Forcing out a lead that was active within its lease needs `--reason` and the user's word; make the `stop_call` of the answer. While leading, write what only you know as it happens: `lead note --kind decided|promised|watch|waiting --text-file <file>`. Details: `references/protocol.md` §Lead seat.

## Several runs and shared things

`init` refuses a second open run for a project (`run_already_open`) unless `--new`. `init --portfolio <repo>,<repo>` starts one run over several repositories (name `all-projects`) next to the project runs; its `status` adds one line per project. Every command on a run takes `--run <name>` (`lock list` accepts it too; `find`, `machine`, `style`, `gc` and `keep` cover the whole computer and take none); without it, the run that knows your session, else the project's only open run; otherwise `ambiguous_run` and nothing is done. `find` lists every open run and the way back. Something that exists once on the computer (phone, signed-in browser, one repository's release, a heavy build): `lock take <name>` before, `lock release <name>` after; `lock_held` names who has it: `lock wait <name>` as a background command (in order, no polling script). A command that needs one: `lock run <name> -- <command>` (waits, renews the lease, releases even on failure, returns its exit code). Judging `take`/`wait` yourself: parse the JSON `ok`, never grep the text (exit 3 when refused, from 4.179.3; older copies exit 0). A real device is `device:<serial>` (names are lowercased); pro-launch refuses it with `device_busy` while another session holds the lock.

## Read on demand

| Read | When |
|---|---|
| `references/waiting.md` | Before starting CI, a build, tests, a deploy, or any wait; the hook refuses blocking calls |
| `references/handover.md` | A run moves to another account, app or computer; what each platform can do |
| `references/usage-limit.md` | A lead or worker is near or at its limit, the watcher is mentioned, `lead.on_limit`, successors |
| `references/runtimes.md` | Dispatching, worker modes (`auto`, `open-tabs`, `spawn`, `subagent`), Paseo or Orca model names, worker permissions |
| `references/workers.md` | A worker reports or fails, a take-over without a handover, recording sub-agents and sessions, the user's way of working (`style`), several runs, locks |
| `references/machines.md` | Before the first `machine add <name>`, `add --machine <name>` (a task on another computer) or `add --on mac,here --check NAME=COMMAND` (one check on every platform, `compare g1`); only Paseo reaches other machines |
| `references/flows.md` | `--flow deploy-first` or `hackathon`, `flow_commands`, steps that run by themselves |
| `references/commands.md` | A command or flag not named above |
| `references/protocol.md` | Messages, the worker preamble, merging, retries, the lead handoff, leases and reaping |
| `references/config.md` | Settings, layers, kinds and tiers, what to put in `version.yml` |
| `references/limits.md` | Something does not work on Windows, Codex, omp, Orca or another machine |
| `../references/config-rules.md` §7 | Where `config.json` lives and how it is edited |
| `../pro-usage-guard/SKILL.md` | Usage rules, `check`, `pick`, `wait`; orchestra reads profiles and go/stop from it |
