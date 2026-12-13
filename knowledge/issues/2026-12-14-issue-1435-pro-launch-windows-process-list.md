---
type: issue-knowledge
id: "issue-1435"
title: "pro-launch reads the Windows process list without PowerShell"
created: 2026-12-14
topics: ["launch", "windows", "performance"]
status: active
related: []
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1435"
capture_mode: "issue-end"
captured_by: "pro-brain"
project: "projectops"
issue: 1435
commit_head: "3e062565"
---

# pro-launch reads the Windows process list without PowerShell

## Decision
- `runtime/windows_processes.py` reads pid, parent, command line and age through the Win32 API (`ctypes`); PowerShell is only the fallback.
- `web close` waits for the browser to exit after `Browser.close` before signalling it.

## Why
- Each PowerShell WMI query took about 1.07 s and `web open` made two, half of its 4 s. The API read takes 0.08 s.
- A SIGTERM during shutdown left the three profile locks behind on macOS.

## Cautions
- Do not add a PowerShell process query on a path that runs per command.
- Time commands on both Windows and macOS: the same code took 1.1 s on macOS and 4 s on Windows.
