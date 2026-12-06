---
type: issue-knowledge
id: "issue-1375"
title: "remote-link --path restores a page path Git Bash rewrote into a Windows file path"
created: 2026-12-06
topics: ["skills", "remote-link", "windows"]
status: active
related: ["[[issue-1370]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1375"
capture_mode: "issue-end"
captured_at: "2026-12-06T22:23:46+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.132.1"
build_number: 670
issue: 1375
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1375"
commit_base: "93f1ddf714c0e95ab1d23f942629b479d3b43098"
commit_head: "489efff9f10624627640906e7e06f94c409928fe"
commit_count: 1
merge_commit: "70b7e154447f382fd2aff3aad76922532ee3a309"
changed_modules: ["plugins"]
main_files: ["plugins/projectops-extras/skills/pro-remote-link/scripts/tunnel/url_path.py", "plugins/projectops-extras/skills/pro-remote-link/scripts/remote_link_cli.py", "plugins/projectops-extras/skills/pro-remote-link/SKILL.md"]
lines_added: 62
lines_deleted: 3
env_or_secret_names: ["EXEPATH"]
---

# remote-link --path restores a page path Git Bash rewrote into a Windows file path

## Decision
- `tunnel/url_path.py` is the argparse type of `--path`: a drive path under the Git install root (EXEPATH, or above bash/sh bin) becomes `/page`; a missing leading slash is added; other drive paths or spaces answer `bad_args` with a MSYS_NO_PATHCONV hint.
- Docs write `--path web-index.html` without the slash.

## Why
- MSYS converts any argument starting with / before Python runs; the CLI built a URL from it and crashed with internal_error.

## Cautions
- Any new CLI option that takes a URL path needs the same type on Windows Git Bash. Not verified on a real Windows machine yet.
