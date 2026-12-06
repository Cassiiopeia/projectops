---
type: issue-knowledge
id: "issue-1360"
title: "pro-orchestra splits heavy work into one lead and many workers across accounts and tools"
created: 2026-12-06
topics: ["skills", "orchestra", "usage-guard", "paseo", "claude-code", "cli"]
status: active
related: ["[[issue-1271]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1360"
capture_mode: "issue-end"
captured_at: "2026-12-06T09:09:03+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.129.0"
build_number: 664
issue: 1360
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1360"
commit_base: "5f05eab1bbbef08a28bc2f7d8da1a7259f749a27"
commit_head: "9218606a7c8c0a12da1e8e367a75d42a916f08e7"
commit_count: 29
changed_modules: ["plugins", "docs", "skills", "(root)", "scripts", ".claude-plugin"]
main_files: ["plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/ledger.py", "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/roster.py", "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/ledger_commands.py", "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/succession.py", "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra_cli.py", "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/store.py", "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/router.py", "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/projectops_paths.py"]
lines_added: 10933
lines_deleted: 1126
env_or_secret_names: ["AGENT_ID_ENV", "SESSION_ID_ENV", "CLAUDE_PLUGIN_ROOT"]
pr: 1361
pr_url: "https://github.com/Cassiiopeia/projectops/pull/1361"
deploy_version: "4.130.0"
---

# pro-orchestra splits heavy work into one lead and many workers across accounts and tools

`/pro-orchestra` (extras) keeps a durable task ledger and roster so one lead agent can hand tasks to generic workers
(Claude Code sub-agents, Paseo agents on other accounts) and survive lost workers and its own handoff.

## Background
One long session that did everything grew to about 300k cache-read tokens per turn and 1,691 Bash calls. Splitting work
by hand across accounts lost state when a worker died or the lead ran out of usage.

## Decision
- The CLI never launches agents: `route`/`dispatch` return the runtime call and the brief, the lead makes the call. Keeps
  the CLI standard-library only and runtime-agnostic. Rejected: adapters that call Paseo or the Agent tool directly.
- Runtime details stay loose (owner decision): Paseo gets a short model name plus a hint and the lead resolves the full
  id with Paseo's own skill. Only safety is strict: one `quoted()` for shell values, identity mapping, the hook's denial
  of worker-opened agent sessions.
- Roles are names bound to sessions, so a lead handoff moves the role without rewriting tasks.
- Leases, not liveness pings: `reap` is two-phase (plan status calls, then `--observed`) so a slow worker is not
  marked lost by guesswork.
- Profile choice reuses usage-guard `go`, expiring quota first, then cheapest tier and lowest pace.

## Code pointers
- `plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra_cli.py` > command table
- `.../orchestra/ledger.py` > claim, lease, overlap, retry; `roster.py` > roles and lineage
- `.../orchestra/router.py` > route; `succession.py` > lead take and handoff; `reaper.py` > reap
- `.../orchestra/store.py` > run lookup (linked worktrees resolve through `git rev-parse --git-common-dir`)
- `plugins/projectops-extras/hooks/orchestra_hook.py` > lineage and worker-session denial (sub-agents by `agent_id` only)

## Cautions
- Lock order is messages state > ledger > roster/decisions. Taking them in another order can deadlock.
- Workers read the real config, so `lease_minutes` (15) applies even in a test with a temp config.
- `lead take` is not atomic across machines yet.
- Lead metrics read the lead transcript; a lead that is also a long dev session inflates them.

## Verification
Real E2E in a scratch repo (lead on `claude:.claude`, Paseo workers on `claude:.claude-b`): killed worker resumed (F1),
real successor took the lead at `handoff_at` 36 (F4), two workers killed with no task lost (F5), loop guard turned the 5th
message into a decision (F6). Run: 4 tasks verified, 24.1 wall minutes, lead 673 output tokens per turn.

## Follow-ups
Phase 2: `cancel`, `stop_and_ask` reset, `dispatch --model`, atomic `lead take`, PowerShell env vars.
