# Working with workers: review, failures, children, one's own way of working

Read when a worker reports, fails, must be recorded, or the user corrects how work is done.

## The user's way of working

When the user corrects how work is done, store it with `style add` (`--text` in English, `--text-user` the user's own words) and say so in one line; read
`style list` first so a new rule does not contradict an old one. Gates say what may be done without asking.
**Gates are only text in the brief today: nothing stops a worker from doing a gated action**, so keep `ask` actions for
yourself and check what a worker did. Details: `references/config.md` §Work style.

### Review

The CLI does not measure diffs: you apply the rule. A small green task (diff under `review.light_max_lines`, default 150,
tests passing, no config, security, data-migration or workflow files) you check yourself and `verify`. Anything bigger or
riskier: `add --kind review --depends-on tN` and dispatch it, on another model or provider than the implementer when one is allowed.
A review (`review`, `ui-review`) can be claimed once tN is `reported`, and the review backlog never holds it back: verify tN after it.

A weak result goes back instead of being failed: `return tN --points-file F` (lines `1: what to change`; the next report
answers each), at most `review.max_rounds` times. A verified task can still go back until a task other than a review that
depends on it has started (`dependants_started`). Reported files: open them, then `verify tN --seen '<what you saw>'`.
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
  It may record itself (`--id` its own agent id, no `--role`) when its shell shows that id, when the id is bound to its session, or when its shell shows no id at all (a Codex shell with `shell_environment_policy.inherit = "core"`) and the id holds a task it claimed; any other agent is `not_lead`.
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

## Several runs on one computer

One project has one lead as a rule; other projects and leads run side by side. `init` refuses a second open run for a
project (`run_already_open`) unless `--new`. Every command takes `--run <name>` (the short name `init` prints, or the id).
Without it: the run that knows your session, else this project's only open run. More than one fit: `ambiguous_run` with the
list, and nothing is done. `find` lists every run that is not closed, including old and damaged ones.

A session of a run cannot `pkill` / `killall` build tools, simulators or browsers by name (the hook refuses it): others share the
computer. It kills the pids it started itself.

Things that exist once on the computer (phone, signed-in browser or messenger, one repository's release, a heavy build):
`lock take <name>` before using it, `lock release <name>` after. For a build or test use `lock run heavy-build -- <command>`: it waits,
renews the lease while the command runs, releases even on failure and returns the command's exit code (3: not granted). One command at a time: a second
`lock run` of the same lock waits, also from the same agent.
A command under `lock run` that uses no processor time for 10 minutes while others queue is told to the lead once (not on Windows).
A long job that can be split runs one `lock run` per batch: a waiting agent gets the lock between batches. After
`take`/`wait` yourself, parse the JSON `ok`; never search the text. When others wait, only the holder is written to, and the lock stays:
a build lock (name has `build`) after 10 minutes with no build; any other (device, simulator, browser) only once its lease has
ended with no use seen (renew or release). Driving the device renews it (pro-launch, or a running maestro / simctl / adb command). `lock_held` names who has it: `lock wait <name>` as a background command (queued in order; returns when yours). A capped self-hosted model has its own seat lock
`model:<id>` (config.md, unlimited profiles); never `lock take` one by hand for a worker. A holder that can never give it back (archived, limit stop, interrupted) loses it to the next in line, a closed but resumable one only after two looks with none of its commands running; a build it left running keeps it until it ends. A closed run's locks
are free; else a lock past its lease passes on only after its holder was seen gone or idle (no answer is not gone). Tell a worker that needs one in its order.
Names are lowercased (`galaxy-R39M207PJ0T` is `galaxy-r39m207pj0t`). A real phone, emulator or simulator is `device:<serial>`
(AVD name or UDID for the others): pro-launch and `lock take` read each other's record, so a device held in one is refused
in the other. pro-launch answers `device_busy` (who, until when) to `app install` and every other action that changes the
device while another session's lock is live (also to a caller with no session id variable: export `LAUNCH_SESSION=<agent id>`);
`lock take` answers `device_leased` while another session's pro-launch lease is live. `lock release device:<serial>` also
gives back the holder's own pro-launch lease (kept while a build of its runs, or when it changed device settings), and
`lock list` shows a device that has no lock but a lease. Check and write of both records run under
one machine-wide lock (`work/launch/_machine/device-bridge.lock`), so two holders cannot get in together; when it cannot be taken
the answer is a refusal (`device_check_busy`), never a pass. The worker brief (line 7) tells every worker: lock first, build +
`app install` or `device preflight` before `flutter run`, and never overwrite a store app (own package id).

## Take over details

`lead take` marks a claimed worker that ended without a report. Where the user told you to take over and the old lead
left no handover, that is `lead take --force --reason '<their words>'`. A worker's finish notice still goes to the
session that started it: after a take-over, wait for reports with `wait`.
