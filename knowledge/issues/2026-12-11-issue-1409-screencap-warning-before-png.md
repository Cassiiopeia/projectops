---
type: issue-knowledge
id: "issue-1409"
title: "adb screencap can print a warning before the PNG bytes"
created: 2026-12-11
topics: ["launch", "android"]
status: active
related: []
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1409"
capture_mode: "issue-end"
captured_at: "2026-12-11T22:06:20+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.135.1"
build_number: 682
issue: 1409
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1409"
commit_base: "e2128544c5b88662164f1a43f8ede27317347c1f"
commit_head: "e6fc34245ad75f276d92037ad659a6855732fac1"
commit_count: 1
commits: ["e6fc34245"]
changed_modules: ["skills"]
main_files: ["skills/pro-launch/scripts/app_input.py", "skills/pro-launch/scripts/pro_launch/commands/app/actions/shot.py"]
lines_added: 11
lines_deleted: 3
---

# adb screencap can print a warning before the PNG bytes

## Decision
- `app_input.py > extract_png()` cuts the output at the PNG signature; `app shot` and the Android backend `grab()` both use it.

## Why
- On multi-display devices `adb exec-out screencap -p` writes a "Multiple displays were found" warning to stdout, so a `startswith` check rejected a valid image.

## Cautions
- Any new reader of `screencap` stdout goes through `extract_png()`.
