---
type: issue-knowledge
id: "issue-1363"
title: "pro-orchestra runs workers in Claude Code, Paseo and Orca behind one closed runtime layer"
created: 2026-12-06
topics: ["skills", "orchestra", "orca", "paseo", "claude-code", "architecture-rules"]
status: active
related: ["[[issue-1360]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1363"
capture_mode: "issue-end"
captured_at: "2026-12-06T13:09:31+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.130.1"
build_number: 666
issue: 1363
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1363"
commit_base: "b6fc6ae77bdbc1ddc44a78a11f3bf4e72896dd5a"
commit_head: "fb35be23d4d0a8ffb065270556c5168cc197b183"
commit_count: 1
changed_modules: ["plugins", "docs", "(root)"]
main_files: ["plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/runtimes/orca.py", "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/dispatch_commands.py", "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/runtimes/__init__.py", "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/runtimes/base.py", "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/caller_identity.py", "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra/setup_flow.py", "plugins/projectops-extras/skills/pro-orchestra/SKILL.md", "plugins/projectops-extras/hooks/orchestra_hook.py"]
lines_added: 716
lines_deleted: 149
env_or_secret_names: ["AGENT_ID_ENV", "SESSION_ID_ENV"]
---

# pro-orchestra runs workers in Claude Code, Paseo and Orca behind one closed runtime layer

## Decision
- Runtimes are adapters in `scripts/orchestra/runtimes/` with one contract (`base.py`) and one registry (`__init__.py`).
  Nothing else names a runtime: env vars, tool names and settings come from the adapter. The rule
  `no-runtime-name-outside-runtimes` fails CI otherwise. A new runtime is one adapter plus one registry line.
- Orca workers start as new tabs (`orca orchestration worker-start --agent`) or take a task in an idle open tab
  of the repo (`--terminal`). `workers.mode` (auto, open-tabs, spawn, subagent) is asked once in setup; auto prefers
  an idle open tab, then a new session in the lead's own runtime.
- Only work that needs its own session (long, or another account) leaves the lead's process, so small tasks never open tabs.

## Why
- The owner runs omp/ompb/ompc-style tabs in Orca and wants open, mostly idle tabs reused rather than new sessions for everything.
- Free Gemini (Antigravity) logins offer few settings, so Orca gets `--model` only when `runtimes.orca.models` maps one.
- Runtime names had leaked into a dozen modules (`PASEO_AGENT_ID`, `mcp__paseo__create_agent`); adding Orca by hand would have doubled that.

## Cautions
- An open tab keeps its own account and model; usage-guard cannot see it, so `--needs-other-account` work skips open tabs.
- `orca account select` is host-wide: it is chained right before `worker-start`.
- A handed tab stays busy until its task is claimed or dispatched again; make each dispatch's call before the next dispatch.
- The open-tab reader depends on `orca agent list` / `terminal list` JSON shapes (paneKey vs tabId:leafId, worktreeId id::path).
  A shape change silently falls back to new tabs.
- The lead's id inside Orca is `$ORCA_TERMINAL_HANDLE` (so worker messages reach its tab); `lead take/resume` still match leads registered by session id.
- Orca commands are quoted with POSIX `shlex.quote` on every OS: Claude Code's Bash tool is Git Bash on Windows.
- A runtime that spawns through a new MCP tool must also be added to the `hooks.json` matcher.

## Verified
Real Orca run: t1 handed to open tab JS_1 and t2 started a new Claude tab; both claimed, reported and verified. Workers are denied
`orca orchestration worker-start` and `mcp__paseo__create_agent` by the hook. Watch tests and the arch ledger pass.
