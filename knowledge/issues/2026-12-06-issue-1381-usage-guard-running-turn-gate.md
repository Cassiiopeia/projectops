---
capture_mode: "issue-end"
captured_at: "2026-12-06T23:36:52+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.132.5"
build_number: 674
issue: 1381
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1381"
commit_base: "e3db3a722cda4cbe5ca0fc9665d020ddcca0d55a"
commit_head: "fe5f9f765dff342535f06adfefb161edccd4f854"
commit_count: 1
changed_modules: ["plugins"]
main_files: ["plugins/projectops-extras/hooks/usage_guard_hook.py", "plugins/projectops-extras/skills/pro-usage-guard/scripts/usage_guard/profiles.py", "plugins/projectops-extras/hooks/hooks.json", "plugins/projectops-extras/skills/pro-usage-guard/SKILL.md"]
lines_added: 68
lines_deleted: 16
title: "usage-guard stops running turns of a capped profile and links same-account folders"
topics: ["usage-guard", "hooks"]
---

## Decision
- The usage-guard PreToolUse hook matches every tool. Non-dispatch tools are denied only on a definite `stop` verdict for this session's own profile, so a running turn or a `/goal` Stop-hook loop ends at its next tool call.
- A Claude folder known only through `CLAUDE_CONFIG_DIR` (Orca, Paseo homes) takes the rules of the listed profile with the same `oauthAccount.accountUuid`.

## Why
- Gating only new agents and prompts let in-flight turns and `/goal` continuations keep burning a capped account (claude-b climbed after the cap).
- Orca creates its own Claude home per profile; it shared claude-b's account but matched no rule.

## Cautions
- Unreadable usage (no login, timeout) never blocks a running turn; prompts still follow `on_unknown`. Keeping this avoids freezing every tool on a network blip.
- A stopped Claude session cannot lift the guard itself. Lift it from Codex or a terminal: `usage_cli.py rules options --enforce-hook off` or `rules remove --index N`, only on the owner's request.
- The in-flight model response still completes; text-only turns are not cut.
- Cost per tool call is about 0.2 s (profile scan + shared 60 s reading).
