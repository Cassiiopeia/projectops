---
type: issue-knowledge
id: "issue-1286"
title: "pro-gbrain and pro-brain wire every Claude Code profile; the default profile means CLAUDE_CONFIG_DIR unset"
created: 2026-11-29
topics: ["gbrain", "pro-gbrain", "pro-brain", "mcp", "claude-code"]
status: active
related: ["[[issue-1285]]", "[[issue-1282]]", "[[issue-1276]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1286"
pr: 1291
pr_url: "https://github.com/Cassiiopeia/projectops/pull/1291"
deploy_version: "4.121.0"
capture_mode: "issue-end"
captured_at: "2026-11-29T21:16:30+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.120.2"
build_number: 651
issue: 1286
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1286"
commit_base: "642361c4429755da0f7e5c876e1cc52be4233b02"
commit_head: "bd5de599c6633c337e2f510d05be258349226a6d"
commit_count: 1
merge_commit: "2a8f8ccbe300f82c0d8ebf5404522ec9b8b33025"
changed_modules: ["plugins", "scripts"]
main_files: ["plugins/projectops-extras/skills/pro-gbrain/scripts/gbrain_ops/profile_wiring.py", "plugins/projectops-extras/skills/pro-brain/scripts/brain/claude_profiles.py", "plugins/projectops-extras/skills/pro-gbrain/scripts/gbrain_ops/claude_profiles.py", "plugins/projectops-extras/skills/pro-gbrain/scripts/gbrain_ops/manage.py", "plugins/projectops-extras/skills/pro-brain/scripts/brain/connect_commands.py", "plugins/projectops-extras/skills/pro-brain/scripts/brain/brain_usage.py", "plugins/projectops-extras/skills/pro-gbrain/references/unified-management.md", "plugins/projectops-extras/skills/pro-brain/scripts/brain_cli.py"]
lines_added: 643
lines_deleted: 19
env_or_secret_names: ["CLAUDE_CONFIG_DIR"]
---

# Every Claude Code profile on one machine

## Summary
One Mac runs several Claude Code profiles (separate `CLAUDE_CONFIG_DIR` folders). pro-gbrain doctor now lists each one with its brain entries, gbrain hooks and transcript coverage. `manage harness --all-profiles` and `brain_cli.py connect --team --all-profiles` wire all of them in one call.

## Decisions
- **Default profile = `CLAUDE_CONFIG_DIR` unset.** Setting it to `~/.claude` makes Claude Code read `~/.claude/.claude.json` instead of `~/.claude.json`, a different profile. `~/.claude` always maps to the unset variable.
- **Hosted brain: copy instead of gbrain setup.** gbrain 0.60 refuses setup when the `gbrain` entry is a URL (`setup_hosted_connection`). Its read hooks (`"_gbrain": "setup-v1"`) call the machine-wide hook launcher, so they are copied from a sibling profile, or built from the launcher.
- **When any profile is hosted, a profile without the entry gets that entry copied.** Running setup there would create a second, local brain.
- **Only read hooks** (SessionStart, UserPromptSubmit). Capture hooks write into a local corpus and are not copied.
- **Transcript ingestion is reported, not scheduled.** doctor names the profiles no scheduler covers and gives the exact ingest command.
- One profile module, original in pro-brain, generated into pro-gbrain by `scripts/sync_extras.py` (it imports nothing from either skill).

## Code pointers
- `plugins/projectops-extras/skills/pro-brain/scripts/brain/claude_profiles.py` > `profile_for_folder()`, `discover_profiles()`, `activated()`
- `plugins/projectops-extras/skills/pro-gbrain/scripts/gbrain_ops/profile_wiring.py` > `plan_hosted()`, `apply_hosted()`, `harness_profiles()`, `check_hosted_entry()`
- `plugins/projectops-extras/skills/pro-gbrain/scripts/gbrain_ops/manage.py` > `_hosted_preview()`, `harness()`
- `plugins/projectops-extras/skills/pro-brain/scripts/brain/connect_commands.py` > `_connect_team_profiles()`

## Cautions
- Edit `claude_profiles.py` only in pro-brain, then run `scripts/sync_extras.py`. The pro-gbrain copy is generated.
- A session started with `CLAUDE_CONFIG_DIR` set passes it to every subprocess. Code that wires another profile must set or remove the variable explicitly (`profile_environment()`).
- Hook writes back up `settings.json` as `settings.json.bak-pro-gbrain-<time>` and never remove existing groups.
- The scheduler scan is duplicated in `manage.detect_existing_runners()` and `profile_wiring._runner_texts()`; merging them is #1293.

## Verification
- On the owner's Mac: four profiles listed, `.claude-c` wired (two hooks added, every other key identical), then all `up_to_date`. A hosted profile shows `hosted_connection` with MCP initialize 200.
- A throwaway HOME covered copying a missing entry and keeping other hooks.
