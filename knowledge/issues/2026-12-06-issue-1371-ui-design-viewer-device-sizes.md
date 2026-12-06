---
type: issue-knowledge
id: "issue-1371"
title: "Mockup viewer frames full documents at real device sizes, warns on wide pages and follows a declared device"
created: 2026-12-06
topics: ["skills", "ui-design", "viewer"]
status: active
related: ["[[issue-1206]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1371"
capture_mode: "issue-end"
captured_at: "2026-12-06T23:23:07+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.132.3"
build_number: 672
issue: 1371
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1371"
commit_base: "59679746c9b10440d6b36e8dd109110db4e5935b"
commit_head: "6551f7c3ac6ef8365cb945a1970bdf33e558f0b8"
commit_count: 1
merge_commit: "b5f70926cee75f3f5d436d11c59e23c5c4597835"
changed_modules: ["skills"]
main_files: ["skills/pro-ui-design/assets/shell.js", "skills/pro-ui-design/assets/shell.html", "skills/pro-ui-design/scripts/pro_ui_design/capture_worker.py", "skills/pro-ui-design/scripts/pro_ui_design/session_commands.py", "skills/pro-ui-design/references/fidelity.md", "skills/pro-ui-design/assets/viewer-i18n.ko.json", "skills/pro-ui-design/SKILL.md"]
lines_added: 134
lines_deleted: 33
---

# Mockup viewer frames full documents at real device sizes, warns on wide pages and follows a declared device

## Decision
- Full-document mockups get a fixed iframe: phone 393x852, tablet 820x1180 (`shell.js` `FRAME_SIZES` <-> `capture_worker.py` `FULL_DOCUMENT_SIZES`, keep both in sync).
- A page wider than the frame shows a notice with a Desktop button.
- Device order: the page `<meta name="ui-design-device">` > the toolbar choice stored in localStorage > config `devices`. Pressing a device overrides the declaration for that page only.
- `start`/`status` return `liveness_check` (key header on `/api/state`) because the url answers an empty 302.

## Why
- Width-only resizing let `100vh` pages stretch to the pane and silently clipped wide comparison boards; agents read the empty 302 as a dead server.

## Cautions
- `.ui-options` frames stay compact; real-size boards are Desktop pages by convention.
