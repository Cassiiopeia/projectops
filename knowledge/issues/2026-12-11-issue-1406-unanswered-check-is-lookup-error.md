---
type: issue-knowledge
id: "issue-1406"
title: "A usage check that does not answer is a lookup error, not unknown usage"
created: 2026-12-11
topics: ["usage-guard", "hooks"]
status: active
related: []
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1406"
capture_mode: "issue-end"
captured_at: "2026-12-11T22:06:19+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.135.1"
build_number: 682
issue: 1406
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1406"
commit_base: "957abb84b414469602a1d69dafbc2cacf505b5a5"
commit_head: "e2128544c5b88662164f1a43f8ede27317347c1f"
commit_count: 1
commits: ["e2128544c"]
changed_modules: ["plugins"]
main_files: ["plugins/projectops-extras/skills/pro-usage-guard/scripts/usage_guard/templates/omp/usage-guard.ts.tmpl", "plugins/projectops-extras/hooks/usage_guard_hook.py", "plugins/projectops-extras/skills/pro-usage-guard/scripts/usage_guard/config.py", "plugins/projectops-extras/skills/pro-usage-guard/scripts/usage_guard/manage.py", "plugins/projectops-extras/hooks/hooks.json", "plugins/projectops-extras/skills/pro-usage-guard/references/rules.md", "plugins/projectops-extras/skills/pro-usage-guard/scripts/usage_cli.py", "plugins/projectops-extras/skills/pro-usage-guard/SKILL.md"]
lines_added: 91
lines_deleted: 44
env_or_secret_names: ["UNLOCK_HINT"]
---

# A usage check that does not answer is a lookup error, not unknown usage

## Decision
- Both hooks (`usage_guard_hook.py > unanswered_reason()`, omp `usage-guard.ts.tmpl`) map a timeout, crash or bad output to `on_lookup_error` (default go). A session with no matching profile stays on `on_unknown`.
- Wait is `check_timeout_seconds` (default 10, max 15). `hooks.json` timeout is 20.

## Why
- A cold Python start takes 2 to 3 s on Windows; the old 3 to 4 s budget plus `on_unknown = stop` locked the owner out of their own prompts.

## Cautions
- Keep `MAX_CHECK_TIMEOUT_SECONDS` below the `hooks.json` timeout, or the harness kills the hook first.
- The running-turn gate keeps a 3 s budget: it never blocks on no answer, so waiting longer only slows every tool call.
- Installed omp extensions change only after `omp-hook install` is run again.
