# Waiting without blocking: the lead always answers, a worker stays reachable

Read before the first CI run, build, test suite, deploy, sleep or poll of a run.

**First rule of the lead: never wait in the foreground.** The user must be able to reach you at any moment, so CI, builds,
test suites, deploys, sleeps and polling never run inside your turn. Start the job, then answer the user or end your turn.

**Workers too.** A message from the lead (a correction, "stop that build") does not reach a worker inside a blocking
command. Anything over about a minute runs as the job below; end your turn and it wakes you.

```bash
"{PYTHON}" "{SCRIPTS}/orchestra_cli.py" wait --for "<command>" [--label L] [--task tN] [--timeout-min M] [--kill-after M]
```

It returns at once. When the job ends, the agent that started it is woken once with the exit code, the time and the log
path (no log text): a worker itself, the lead's own jobs the lead seated *then*. A worker that cannot be woken (limit
stop, ended session) is told to the lead once, with why. "Still running" is said only with `--timeout-min`, to the owner,
and the job goes on; only `--kill-after` stops it. A wake-up that cannot be delivered stays in `lead inbox`; a stopped job or a closed run wakes nobody.
`wait --list` and `wait --status <id>` show jobs.

To wait for workers, `wait --worker tN` (repeatable) or `wait --workers` adds them to the run's one watcher. It wakes
whoever leads only on a report, failure, stall, unclaimed dispatch or ended worker, each event once, events close
together in one message, and never because time passed. `wait --cancel <job>`, `wait --cancel --task tN` or
`wait --cancel --all-workers` end waits silently.
A stall is a lease that ran out on a worker that no longer writes. A missed heartbeat alone is not one: a session that
wrote within 5 minutes, or that waits on its own background command or heartbeat timer (up to 60 minutes after the
session's last move, not after the lease ended), is left alone. When Paseo's agent list cannot be read, nothing is told;
after 60 minutes in a row the lead is told the worker cannot be checked. Claude Code, Orca and Codex workers give no
running or background signal: for them only the transcript counts, so a wait longer than 5 minutes past the lease is
reported.

| Your session | How to wait |
|---|---|
| Claude Code | the harness background command (`run_in_background: true`) wakes you by itself; `wait` also works under Paseo and Orca. Outside them `wait` answers `no_wake_way`: run it with `--here` in the background |
| Codex in Paseo | `wait`: a finished background command of its own does not wake it |
| omp or another agent in Paseo | `wait` (not measured) |
| Orca terminal | `wait`, delivered with `orca orchestration send` (read from its help, not measured). Orca also wakes you on each worker's `worker_done`; Orca has no wait for one dispatch, so use `wait --worker tN` for that |
| omp (also in Orca) | Before you end your turn to wait, mark your own todo items done or drop them: omp interrupts a turn that ends with open todos (`Reminder 1/3`). The ledger, not your todo list, keeps what is still open |

While you hold the seat, the hook refuses the calls listed in `scripts/orchestra/runtimes/blocking_calls.json` and
foreground sleeps over `lead.foreground_seconds` (20), and names the form that works. A matched call whose own tool
timeout is that short passes. `ORCHESTRA_WAIT_OK=1` in front runs a command anyway; `lead.wait_guard=off` turns it off.
An unknown slow command cannot be refused: you are told after it took longer, and `log/orchestra/slow_calls.jsonl`
keeps the time (never the command).
