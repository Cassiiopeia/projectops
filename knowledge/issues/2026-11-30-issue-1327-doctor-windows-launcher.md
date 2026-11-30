---
type: issue-knowledge
id: "issue-1327"
title: "pro-gbrain doctor previews setup with the MSYS launcher on Windows and reads real wiring when setup refuses; harness apply keeps the native path"
created: 2026-11-30
topics: ["pro-gbrain", "windows", "harness"]
status: active
related: ["[[issue-1316]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1327"
issues: [1327]
commits: ["6a4cc35d", "d10fd6cc"]
capture_mode: "issue-end"
captured_at: "2026-11-30T18:50:00+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.126.2"
changed_modules: ["plugins"]
main_files: ["plugins/projectops-extras/skills/pro-gbrain/scripts/gbrain_ops/runtime.py", "plugins/projectops-extras/skills/pro-gbrain/scripts/gbrain_ops/manage.py"]
---

# Windows launcher handling in pro-gbrain

## Decisions
- GBrain setup accepts only launchers that start with `/` (upstream bug); the MSYS form `/c/...` passes, `C:\...` does not.
- **Doctor (read-only)** passes the MSYS form; on refusal it reports `harness_launcher_unresolved` with the wiring read from the harness config instead of `gbrain_failed`.
- **Harness apply** keeps the native path and the manual stdio registration fallback: an MSYS path written as a stdio MCP `command` may not start outside Git Bash.

## Code pointers
- `runtime.setup_launcher_arguments(env, is_msys_form_allowed)`, `runtime.to_msys_path`, `runtime.is_launcher_unresolved`
- `manage._harness_inventory`, `manage._wiring_without_setup`, `manage._launcher_unresolved`

## Cautions
- If a Windows check shows MSYS stdio commands do start from GUI hosts, apply could use the MSYS form too; until then do not switch it.

## Verification
- Simulated Windows and posix cases; real macOS doctor unchanged; no real Windows run.
