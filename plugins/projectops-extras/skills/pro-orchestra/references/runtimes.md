# Runtimes, worker modes and permissions

Read when you dispatch a worker, change how workers start, or a runtime call is rejected.

## Runtime details stay loose

`dispatch` returns a runtime call with short model names (`opus`, `sonnet`) and a hint. You drive Paseo with Paseo's own
skill and resolve the exact model id (`list_models`) and session mode yourself; a rejected name is retried once with the
resolved id. `runtimes.paseo.models` and `runtimes.paseo.mode` are optional overrides, empty by default. An Orca worker
starts on its agent's own default model unless the model is a full id or `runtimes.orca.models` maps the short name to an id from `orca agent models`
(an Antigravity free login may offer no choice at all). An unlimited profile (`config.md`) starts with its own model id as it
is: Paseo provider `omp/custom-provider/redhorse`, Orca `--agent omp --model custom-provider/redhorse`.

## Runtimes and worker modes

| Runtime | Worker | Account | Calls |
|---|---|---|---|
| `claude-code` | In-process sub-agent (`Agent`) | The lead's | `Agent`, `SendMessage`, `TaskStop` |
| `paseo` | New agent session | Per agent: the Paseo provider (`claude-b/<model>`); an unlimited profile: its `omp` or `pi` | `mcp__paseo__*` |
| `orca` | New tab (`orca orchestration worker-start --agent claude\|codex\|antigravity\|omp\|pi`) or an idle open tab (`--terminal`) | New tab: host-wide `orca account select` the call runs first when usage-guard maps the profile (`agent-map orca`); unmapped with a second Claude account: a tab opened with that profile's `CLAUDE_CONFIG_DIR`, then `worker-start --terminal` (otherwise `orca_profile_unavailable`). Such a tab is external to Orca: `worker-stop` does not end it, close the tab; an unlimited profile: none; open tab: its own | Bash: `orca orchestration worker-start`, `send`, `worker-show`, `worker-stop` |

Only work that needs its own session (`route` says `session`: long, or another account) leaves the lead's process, so a small
or short task never opens a tab. `workers.mode` decides how such a worker starts; setup asks once, only when the machine offers
two ways or more, and remembers the answer:

- `auto` (default): an idle open tab of this repo first (no new tab), else a new session in the runtime the lead runs in,
  else the first detected one.
- `open-tabs`: idle open tabs only (`no_open_worker` when none is idle). `spawn`: new sessions only. `subagent`: in-process only.

Orca specifics: `runtimes.orca.agents` maps a provider to another Orca agent (for example `{"claude": "omp"}` for omp
profiles). Orca wakes the lead on a worker's `worker_done` message, so the brief of an Orca worker says to send it once
after `report` (or `fail`), with the task and dispatch ids Orca gave it. An open tab keeps its own account and model, so usage-guard cannot gate it. Messages to a terminal handle are lost
when that terminal closes; the ledger keeps the outcome. A new runtime is one adapter in `scripts/orchestra/runtimes/` plus
one registry line; the rule `no-runtime-name-outside-runtimes` fails CI when a runtime name leaks elsewhere.

Run the CLI from the repo folder: a run belongs to the folder's project, so from another folder it is not found. A lead
that runs elsewhere (an Orca bot folder such as `~/.orca/bots/<name>`) starts with `init --repo <path>`; later commands
find the run by its session or agent id, or by `--run <name>`.
Claude started for the first time in a folder (an Orca tab, a terminal) stops at the folder trust prompt: tell the user
and wait. Never answer that prompt, or any permission prompt, for them.

## Worker permissions

Workers start without permission prompts by default (`workers.permissions=bypass`): do not ask the user before making the
`dispatch` call, and start a lead's successor session the same way. What `dispatch` can set differs by runtime:

| Runtime | With `bypass` |
|---|---|
| `paseo` | The call carries `settings.modeId`: `bypassPermissions` (Claude), `full-access` (Codex), `full` (omp; none when `runtimes.paseo.mode` names a restrictive mode omp lacks); others get none |
| `claude-code` | The Agent tool takes no mode: a sub-agent runs with the lead session's permission mode |
| `orca` | No flag exists: Orca adds the arguments of its own agent settings (keep `--dangerously-skip-permissions` for Claude, `--dangerously-bypass-approvals-and-sandbox` for Codex); an open tab keeps its own mode |

To go back to each runtime's own default: `setup --answer workers.permissions=runtime-default --apply --yes`.
`runtimes.paseo.mode` still names one exact Paseo mode and wins. A repo's `version.yml` can only make this stricter.
Nothing but the worker's prompt limits a bypass worker (the brief's line 13 and `forbid`): these are instructions, not
enforcement, so keep work that must not go wrong in the lead or set `runtime-default`.

A worker on another machine follows the same setting: `dispatch` puts the never-asking mode of its agent into the call
(a custom provider counts as the one it is named after, `claude-b` as Claude). A mode named for the machine wins, and with
`runtime-default` it starts in the reviewed automatic mode `auto`.
