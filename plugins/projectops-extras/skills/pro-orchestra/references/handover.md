# Handover across apps and computers

Read when a run has to continue on another account, app or computer.

| Lead or worker | macOS | Windows |
|---|---|---|
| Paseo lead: woken by a finished worker after `lead take` | yes, waits are re-armed by `lead take` (`waits_armed`) | no watcher; `wait` jobs are re-armed and wake the new lead (measured on a run whose ledger is on that PC) |
| Claude Code lead: woken by a finished worker after `lead take` | run each `waits_manual` command as a background command; nothing can message the session from outside | same, not measured |
| Orca lead | wake by `orchestration send` (in the code, not measured here) | not measured |
| Successor started by the watcher at the handoff point | yes, through the Paseo CLI (checked with a stand-in CLI, not yet with a live session) | not yet checked with a live session |
| Worker on another computer | started through Paseo hosts (`dispatch` with `--machine`) | same; a worker started on a Windows host by a macOS lead took later orders from it |
| Lead successor on another computer | no | no |

## A lead of another vendor

A Codex session (under Paseo) takes over the same run like any successor. It cannot reach the old lead's in-process
(Agent tool) workers, and it runs the plugin hooks only after `/hooks` trusted them; `lead take` warns about both. A vendor
whose session shows no account sign (Antigravity) is never chosen as a lead successor for another vendor's run.

## Why a lead cannot move to another computer yet

- The ledger, roster, seat lock and `handoff.md` are files under `PROJECTOPS_HOME` on the lead's computer. A lock on a
  local file cannot keep two computers from both believing they lead.
- The successor's first message names local paths and the local CLI.
- The watcher starts sessions with the local Paseo CLI only. On Windows it runs, but no system notification is shown.

## Design for it

One computer keeps the ledger for the whole run (the origin). A successor elsewhere never gets a copy: it runs every
orchestra command on the origin (an SSH command, or a Paseo terminal there), so the seat lock and the term stay the one
source of truth and two leads stay impossible. Still needed: a way to run a command on the origin from each platform, a
package without origin-only paths, and a wake that reaches a session on the other computer (`send` with its host).
Until then, when the origin's accounts are all full, the run waits for the reset.

## Which account a new session really uses

A Paseo provider that sets no config folder inherits the daemon's `CLAUDE_CONFIG_DIR`. For the default account add a provider whose `env` sets `CLAUDE_CONFIG_DIR` to `""` (never the folder path, the login is lost). A dispatched worker or successor that comes up on another account gets `wrong_account`; that provider is not picked again for a day.
