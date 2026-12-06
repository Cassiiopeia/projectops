---
type: issue-knowledge
id: "issue-1374"
title: "The fixed entry point replaces itself with a newer installed copy when it meets an unknown skill"
created: 2026-12-06
topics: ["skills", "cli", "entry-point"]
status: active
related: ["[[issue-1370]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1374"
capture_mode: "issue-end"
captured_at: "2026-12-06T22:23:45+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.132.1"
build_number: 670
issue: 1374
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1374"
commit_base: "47e47b1112de1087435a0f54493288439b82b9c0"
commit_head: "93f1ddf714c0e95ab1d23f942629b479d3b43098"
commit_count: 1
merge_commit: "70b7e154447f382fd2aff3aad76922532ee3a309"
changed_modules: ["plugins", "scripts", "skills"]
main_files: ["scripts/projectops_cli.py", "plugins/projectops-extras/skills/references/script-invocation.md", "skills/references/script-invocation.md"]
lines_added: 48
lines_deleted: 5
---

# The fixed entry point replaces itself with a newer installed copy when it meets an unknown skill

## Decision
- `scripts/projectops_cli.py` (RESOLVER_REVISION 11): an unknown skill triggers `find_newer_resolver()` (PROJECTOPS_SKILLS_ROOT, checkout, core plugin cache); a higher revision replaces `~/.projectops/bin/projectops_cli.py` and runs with the same arguments.

## Why
- Only core CLIs refreshed the entry point (`common/stable_entry.py`), so a machine whose first call after an update was an extras skill kept an entry point that did not know it.

## Cautions
- Bump RESOLVER_REVISION whenever this file, SKILL_CLIS or EXTRAS_SKILL_CLIS change, or installed copies never update.
- Copies older than revision 11 cannot self-update; the extras fallback block covers them once.
