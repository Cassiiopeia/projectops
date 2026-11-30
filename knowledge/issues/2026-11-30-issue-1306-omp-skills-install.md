---
type: issue-knowledge
id: "issue-1306"
title: "npx projectops --mode skills installs, upgrades and removes the projectops plugin in omp (oh-my-pi)"
created: 2026-11-30
topics: ["installer", "skills", "omp"]
status: active
related: ["[[issue-1316]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1306"
issues: [1306]
commits: ["b018f363"]
capture_mode: "issue-end"
captured_at: "2026-11-30T18:30:00+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.126.2"
changed_modules: ["src"]
main_files: ["src/core/ide/adapters/omp.js"]
---

# omp as a skills install target

## Summary
omp reads the same Claude-style `projectops-marketplace`, so the adapter drives `omp plugin` instead of copying files.

## Decisions
- **Use omp's plugin manager**, not a file copy: install = `plugin marketplace add Cassiiopeia/projectops` + `plugin install projectops@projectops-marketplace --scope user`; update = `plugin marketplace update` then `plugin upgrade` (upgrade only sees the local catalog); remove = `plugin uninstall`.
- **Read results back from `omp plugin list --json`**; omp exit codes do not say "already exists" reliably.
- **Extras follow upgrades but not removal**: an installed `projectops-extras` is upgraded with the core plugin; remove leaves it and prints the uninstall command.
- Missing `omp` is a notice with the manual commands, not an error.

## Cautions
- omp does not auto-upgrade marketplace plugins (`marketplace.autoUpdate` defaults to `notify`); the install message points to `omp config set marketplace.autoUpdate auto`.
- Plugins live in `~/.omp/plugins` on Windows and macOS; several omp profiles share it, so one install covers them all.

## Verification
- Windows 11 and macOS (omp 19.3.0): fresh install, upgrade from 4.126.0 (core + extras) and remove, through the adapter the wizard calls.
