---
type: issue-knowledge
id: "issue-1329"
title: "detect-release-context counts deploy as a tier only when deploy_trigger_branch is set or a workflow is triggered by it"
created: 2026-11-30
topics: ["pro-changelog-deploy", "release-shape", "branches"]
status: active
related: []
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1329"
issues: [1329]
commits: ["bee9af64"]
capture_mode: "issue-end"
captured_at: "2026-11-30T18:15:00+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.126.2"
build_number: 660
commit_base: "4acb88f57308a1281689a6a98e2f7212a7673e80"
commit_head: "bee9af64b71933b720adfb0bab948ce64a846582"
commit_count: 1
changed_modules: ["skills"]
main_files: ["skills/pro-changelog-deploy/scripts/release_tools.py"]
lines_added: 24
lines_deleted: 2
---

# A leftover deploy branch is not a deploy tier

## Summary
Deploying four app repos, `detect-release-context` told one repo (deploys on a `main` push, old unused `deploy` branch) to promote `main` → `deploy`. That would have pushed hundreds of commits into a dead branch.

## Decisions
- **Missing `deploy_trigger_branch` means the default branch deploys** (the documented meaning). The old fallback to `deploy` is kept only when a workflow actually lists `deploy` under `branches:`, so repos that relied on the fallback and really deploy from `deploy` keep `three_tier`.
- Workflow scan over a git-history signal (age, distance): trigger configuration is what decides where deploys run.

## Code pointers
- `skills/pro-changelog-deploy/scripts/release_tools.py` > `detect_release_shape()`, `has_workflow_triggered_by_branch()`

## Cautions
- The scan reads the local working tree; a stale local checkout of the app repo gives stale answers (the same is true of `version.yml`). Fetch or check out the default branch first.
- Branch names match exactly (`deploy-preview`, `feature/deploy` do not count).

## Verification
- Four real app repos match their release history (standard, three_tier, standard, deploy_branch); pattern cases checked in a scratch script.
