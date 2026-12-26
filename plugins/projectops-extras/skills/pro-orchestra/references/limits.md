# Known limits

Read when something does not work as expected on Windows, Codex, omp, Orca or another machine.

- The watcher runs on this computer: asleep or off, nothing is noticed until it wakes. On Windows no system notification is shown.
  Proof needs a transcript it can find (Claude Code; pi): a stopped Codex or other session gets the warnings only.
  Proof B needs Paseo to say nothing is running. It was checked with recorded transcripts and made-up usage, not with a
  real limit. A successor starts only through Paseo (Orca and other apps: `tell` or `wait`).
- The no-waiting guard is a list of known calls, not a judgment: a slow script or command it does not list runs, and is
  reported only afterwards (from the hook input's `duration_ms`). It was exercised in Claude Code; in Codex and omp it was not.
- On Windows a harness sandbox that kills child processes would end a `wait` job (not tested).
- No `cancel` command: a task that is no longer wanted stays in the ledger (fail it, or leave it and `close --force`).
- No reset after `stop_and_ask`: add a new task for the same work once the user has decided.
- PowerShell workers need `PASEO_AGENT_ID` and the session id variable set by hand (the brief uses `"$NAME"` references).
- Codex: its hooks use the same input as Claude Code (`Bash`, `session_id` = `$CODEX_SESSION_ID`), so the lineage hook works
  once Codex trusts the projectops-extras hooks (`/hooks` in Codex); a Codex sub-agent is not recorded as a child.
  Before relying on a scheduled or started Codex run (for example an Orca automation), trust them once: an untrusted or
  changed hook stops the run at the "Hooks need review" screen and the prompt never runs.
- omp: it does not read `hooks.json`; it loads `hooks/pre/orchestra_lineage.ts`, which feeds omp's bash calls to the same
  hook with `$PI_SESSION_ID` as the session id. omp sub-agents are not recorded as children.
- `lead take --force` from two sessions one after the other succeeds twice: the later one leads and the earlier one is refused
  at its next command. Two that arrive at the same instant: one wins (`lead_changed`).
- A replaced lead is stopped by the CLI and by the hook. In a runtime without the hook (or a session the roster cannot
  recognise) its direct runtime calls to workers are not blocked.
- Model seats skip hand-opened sessions and omp sub-agents. One omp session takes up to 1 + `task.maxConcurrency` (32) slots:
  `omp config set task.maxConcurrency 1` (or `task.maxRecursionDepth 0`), `max_sessions` x that <= the server's slots
  (`--parallel`, `--max-num-seqs`).
- Unlimited profiles: not run on macOS, with pi or in a real Orca; `setup` reads `models.yml` by indentation only.
- Orca: open tabs are found from the `orca agent list` / `terminal list` JSON; if Orca changes that shape, none are found
  and dispatch starts new tabs instead. A new tab's account switch is host-wide; remote Orca servers (`worker-start --on`) are not used.
- Another machine's usage limits cannot be read from here, and stopping a worker there is a request, not a kill.
