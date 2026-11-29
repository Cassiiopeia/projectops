---
type: issue-knowledge
id: "issue-1226"
title: "desktop passes a macOS keychain-access prompt only with --allow-keychain-prompt; every other secure prompt stays person-only"
created: 2026-11-29
topics: ["security", "launch", "desktop", "macos"]
status: active
related: ["[[issue-1239]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1226"
pr: 1297
pr_url: "https://github.com/Cassiiopeia/projectops/pull/1297"
deploy_version: "4.122.0"
issue: 1226
capture_mode: "issue-end"
captured_at: "2026-11-29T21:22:48+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.121.0"
build_number: 652
commit_base: "a7399d6b0de4ee0d9fad03ec371f2f0983b81bac"
commit_head: "891cf0b197de8c83cc07af72e5f149057152a048"
commit_count: 1
commits: ["891cf0b19"]
changed_modules: ["skills", "scripts"]
main_files: ["skills/pro-launch/scripts/pro_launch/commands/desktop/__init__.py", "skills/pro-launch/scripts/desktop_backends/macos_nodes.py", "skills/pro-launch/scripts/desktop_backends/macos_ax.py", "skills/pro-launch/references/desktop.md", "skills/pro-launch/scripts/pro_launch/commands/desktop/options.py", "skills/pro-launch/scripts/desktop_input.py", "scripts/tests/korean_line_budget.json", "skills/pro-desktop-control/SKILL.md"]
lines_added: 171
lines_deleted: 18
---

# Keychain prompt opt-in in pro-launch desktop

## Summary
The owner, working remotely, could not answer a macOS keychain-access prompt, and desktop refused every action while a `SecurityAgent` window was in front. A per-call flag now lets the agent answer only a prompt it positively classifies as keychain access.

## Decisions
- **Owner decision: opt in per call, keychain only.** The login window, the lock screen, administrator authentication, the System keychain, Windows UAC and anything unreadable stay person-only (`secure_prompt_not_keychain`). Rejected: a general "allow secure prompts" switch.
- **The flag needs the user's yes for that prompt in this conversation**, never an earlier yes. The CLI cannot see consent, so the rule lives in SKILL.md and desktop.md.
- **Two signals for keychain** (a keychain word and an access phrase), and admin wording is checked first: "make changes to the System keychain" names the keychain but is admin authentication.
- **Fail safe:** an unreadable prompt is `unknown` and stays blocked.
- **Text only through `--cred` / `--text-env`**, same rule as password fields, so the value never reaches the command line or logs.

## Code pointers
- `skills/pro-launch/scripts/desktop_backends/macos_nodes.py` > `classify_secure_prompt()`, `classify_secure_screen()` (word lists are compared data, hence the Korean line budget +3)
- `skills/pro-launch/scripts/desktop_backends/macos_ax.py` > `secure_prompt_verdict()`
- `skills/pro-launch/scripts/pro_launch/commands/desktop/__init__.py` > `secure_prompt_gate()`, `approve_keychain_prompt()`, `input_gate()`

## Cautions
- Not yet run against a real keychain prompt. If macOS does not expose the prompt body to the accessibility reader, the feature does nothing (blocked as `unknown`). Capture a real prompt in both languages and adjust the word lists.
- A `click --ref` on the prompt's own window skips `--confirm-mutating`; keep that waiver tied to the prompt's pid.
- New secure-window owners must be added as person-only unless the owner decides otherwise.

## Verification
- Fake prompt data for every kind and a fake backend for the gate; normal desktop behavior unchanged on the real screen.
