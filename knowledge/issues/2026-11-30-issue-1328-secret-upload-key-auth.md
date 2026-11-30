---
type: issue-knowledge
id: "issue-1328"
title: "SECRET-FILE-UPLOAD supports SSH_AUTH_METHOD=key; key mode sends no password and uses plain sudo"
created: 2026-11-30
topics: ["workflows", "secrets", "ssh"]
status: active
related: []
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1328"
issues: [1328]
commits: ["4edb8a75"]
capture_mode: "issue-end"
captured_at: "2026-11-30T18:35:00+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.126.2"
changed_modules: [".github"]
main_files: [".github/workflows/project-types/common/secret-backup/PROJECT-COMMON-SECRET-FILE-UPLOAD.yaml"]
---

# Key auth for the secret upload workflow

## Decisions
- Same `SSH_AUTH_METHOD` switch as the server-deploy templates, default `password`.
- Unlike server-deploy, only the selected credential is passed to `appleboy/ssh-action`, so key mode never carries the password.
- Key mode needs passwordless sudo on the server (plain `sudo`, matching server-deploy).

## Cautions
- Install-once group: updates never rewrite an existing copy, so existing repos must reinstall or edit the file to get key mode (and their own value is never lost).

## Verification
- YAML parse, permissions watch test, actionlint (no new findings), shell run of the sudo choice; no real server run.
