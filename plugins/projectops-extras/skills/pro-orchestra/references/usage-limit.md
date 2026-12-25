# When the usage limit comes

Read when `init` or `status` mentions the watcher, an account is near its limit, or a lead or worker stopped.

A lead or worker at its limit cannot take another turn, so one small process without a model watches all open runs from
outside: the first run starts it, it ends with the last. `init` says so once; `lead take`, `status` and `lead check`
start it again when it died. `watch` shows it, `watch --off` / `--on` switches one run, `lead.watch=off` for good.
With a `PROJECTOPS_HOME` of its own (tests, trials) a run is watched only after `watch --on`.

| It sees | It does |
|---|---|
| The lead's account at 80%, or full within 30 minutes at this speed | tells the lead once: no new worker there, save points |
| The lead's five-hour window at its handoff point (`config.md`: by plan or profile), or nearly full at this speed | `lead.on_limit=successor`: starts the successor now, while the old lead still has room; otherwise tells the lead once to run `lead check` and hand over |
| The lead or a worker at its limit, proven | `lead.on_limit`: `wait` (default: wakes it after the reset, one per look), `tell` (inbox, system notification, the sentence to paste) or `successor` (starts a new session in its place) |

When the stopped lead's account resets late and an earlier lead's account is free, that earlier lead is asked to take
over (no new session, so the daily cap on successors does not hold it back). An account already
at its handoff point (percent used, or minutes left) is not asked: it is looked at again after its reset. A stopped lead whose seat has moved on is
dropped from the waiting list, not woken.
A worker that waits for the reset is not reported as closed when the app unloads its quiet session: the wake brings it back.

A worker stopped by a limit is marked in the ledger (`limit_stop`), so it is not taken for a crash. With `tell` its task is
also set to `interrupted`; `reap` then lists it under `limit_stopped` and, once usage-guard says go for that account, names
`dispatch <id> --profile <alias>`. Run `reap` at `lead take`, after a wake-up and after `usage-guard wait` returns.

A stop at your own cap counts too (a usage-guard rule such as 90% of the five-hour window). Waking needs usage-guard to say go
for that account, so a cap is never crossed. `watch --auto-next on` (one run at a time) also gives an idle worker the next ready task: never a held one
(`add --hold`, `hold tN`, `hold tN --release`), never while a lock it needs (`add --lock device:<serial>`) is held or waited
for, and with `--auto-next-below 70` only while every window of the account is under 70%. A device or release task needs its
`--lock` or `--hold`: the title alone does not tell. A task added less than 10 minutes ago is left alone, and
`watch --rest <agent>` / `--wake <agent>` keeps a worker the lead told to stand down out of it.
`watch --rest <agent> --until 14:20` also works with auto next off: the watcher says nothing about that worker's
closed, ended or silent session before the time, and tells it once if it still rests afterwards.
If you wake that worker before the time, run `watch --wake <agent>`, or a session that closes again stays unreported.
The watcher runs on macOS, Linux and Windows.

Proof, one of: (C) usage-guard says stop for the account and the session stands still as in (B); (A) the transcript ends at the usage-limit error and the window is full; (B) the window is full, the
transcript has been quiet for 10 minutes, the runtime says nothing is running and no job of that agent is alive. Silence
alone never counts, and a usage that cannot be read (refused, stale, estimated) is unknown: nothing is concluded.
All runs share one usage reading, renewed every 10 minutes, every 2 when an account is at 70% or nearly full.
A full window with a silent session whose transcript cannot be read (a Codex session) is not proof: you are told, nothing
is started. `handoff.md` is written again by code after every change of the run.

At the handoff point there is one successor per lead term: it is recorded before the session opens, `lead check` then
answers `successor_started`, a `lead check` that already asked for a successor gets 10 minutes to open it first, and a
successor that has not run `lead take` within 30 minutes counts as lost. `lead take`, `lead check`, `init` and `setup`
warn when nothing would pass the lead on (watcher off, no app to start one, account unknown, no account with room).

With `successor` (ask the user first: it starts a session on another account by itself), the account is one the
succession policy and usage-guard allow and that is below the handoff point; the new session gets three lines and the
path of a file with the rest. A worker's task is marked interrupted and keeps its branch and worktree. One start per
limit, four a day, then `tell`; no account with room or no app that can start one means `wait`. Today only Paseo can.

`find` lists every open run on this computer: goal, project, lead, app and account, why it stands still and the way
back. A session that opens in such a project is told in one line.

`setup` asks what should happen at a limit; unanswered it stays `wait`. A successor on an account listed in
`lead.transcript_for` (your own config only) is also given the old transcript to read for missing notes, which it marks
"not confirmed". This sends the conversation to that account's vendor.

What the watcher finds wrong (a limit, a lost owner, low disk, a wake held back, a wait that ran out) is also recorded for
the computer: `anomaly list`; `anomaly note <symptom> --checked "<what it looks like now>" [--issue <url>]`. From the
second time on the message asks for an issue until one is noted.
