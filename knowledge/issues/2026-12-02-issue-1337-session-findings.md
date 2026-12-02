---
type: issue-knowledge
id: "issue-1337"
title: "Desktop window ambiguity is refused, TestFlight wizard leaves Debug signing alone, secrets check and main + deploy layout"
created: 2026-12-02
topics: ["pro-launch", "pro-desktop-control", "testflight-wizard", "pro-github", "installer", "release-shape"]
status: active
related: ["issue-1329"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1337"
issues: [1337]
commits: ["11dcfd91", "c7853cb3", "16b5bff9", "8e4bad80", "5c895fc6"]
capture_mode: "issue-end"
captured_at: "2026-12-02T12:31:40+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic", "flutter"]
app_version: "4.127.0"
build_number: 
changed_modules: ["skills", "scripts", "src", ".github"]
main_files: ["skills/pro-launch/scripts/desktop_backends/macos_nodes.py", "skills/pro-launch/scripts/runtime/agent_env.py", ".github/util/flutter/testflight-wizard/testflight-wizard.py", "skills/pro-github/scripts/pro_github/workflow_requirements.py", "src/core/branch-sub.js", "skills/pro-changelog-deploy/scripts/deploy_workflows.py"]
---

# Session findings from a long TestFlight setup

## Summary
Seven tool failures from one iOS TestFlight setup session plus a request for a main + deploy layout, fixed in four packages.

## Decisions
- **Window matching**: exact title > exact app > substring; several matches return `ambiguous_window` with candidates instead of picking one. `--window-id` targets a handle; every result carries `window_id`.
- **Agent environment prefixes** to strip live in one list (`runtime/agent_env.py`); doctor checks are list entries so a new check is one entry.
- **Wizard signing touches only Release and Profile**; Debug stays automatic so local runs keep working. Reusing a certificate exports one chosen identity, never creates or revokes.
- **secrets check compares names only**; the wizard that produces each secret comes from `setup_wizards` in `src/core/project-types.json` (one place, also generates the guide links).
- **No new option for main + deploy**: development branch = default branch + `deploy_trigger_branch` already describes it; the installer now moves release landing workflows to the deploy branch.

## Cautions
- Exporting from the real login keychain asks the user for the login password; the agent must not answer that prompt. The keychain gate does not recognise the export prompt wording.
- A real Actions run of main + deploy and a real Apple sign-in page were not verified.

## Verification
- Two-window ambiguity and TextEdit key routing on this Mac, flutter scratch project build settings, temp-keychain export, `secrets check` on EarLocAlert (13 workflows ready), release shape of four app repos, watch tests.
