---
type: issue-knowledge
id: "issue-1226"
title: "--allow-keychain-prompt verified on real macOS prompts; Korean unlock wording 사용하고자 added"
created: 2026-11-30
topics: ["pro-launch", "desktop", "macos", "keychain"]
status: active
related: []
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1226"
issues: [1226]
commits: ["79eee52f"]
capture_mode: "issue-end"
captured_at: "2026-11-30T19:10:00+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.126.2"
changed_modules: ["skills"]
main_files: ["skills/pro-launch/scripts/desktop_backends/macos_nodes.py"]
---

# Keychain prompt gate, real verification

## Decisions
- The classifier compares prompt text against word lists; every UI language form of a keychain prompt must be listed. Korean uses both `사용하려고` (item access) and `사용하고자` (keychain unlock).
- Unlock prompts of a user keychain count as keychain prompts (same as English `wants to use the … keychain`); admin and System keychain prompts stay person-only.

## How to verify without real secrets
- Item access prompt: `security add-generic-password -s <probe> -w dummy -T ""` then `security find-generic-password -s <probe> -w`.
- Unlock prompt with typing: `security create-keychain -p <test pw> /tmp/x.keychain-db`, add an item, `lock-keychain`, then read it; type the test password with `--text-env`.
- Admin prompt: `osascript -e 'do shell script "true" with administrator privileges'` (kill osascript to dismiss).

## Cautions
- A SecurityAgent prompt can outlive the requesting process (securityd re-shows it after SecurityAgent restarts); answer it rather than killing processes.
- Delete probe items and keychain files afterwards.
