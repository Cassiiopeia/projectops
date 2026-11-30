---
type: issue-knowledge
id: "issue-1317-1318"
title: "Android jobs ask Ruby 3.4 (3.4.1 has no ubuntu-26.04 build); tester notes pick the nearest base branch and cut lines to 120 characters"
created: 2026-11-30
topics: ["workflows", "firebase", "testflight", "ruby"]
status: active
related: ["[[issue-1303]]", "[[issue-1304]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1318"
issues: [1317, 1318]
pr: 1319
pr_url: "https://github.com/Cassiiopeia/projectops/pull/1319"
deploy_version: "4.126.0"
commits: ["e2602fc2", "7361097f"]
capture_mode: "issue-end"
captured_at: "2026-11-30T15:19:11+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.125.0"
build_number: 657
commit_base: "38b6ddd779c08dc678c6e14ccb35b744a8007926"
commit_head: "7361097f015a062b985c12573e166de7cf3e8925"
commit_count: 2
commits: ["7361097f0", "e2602fc2f"]
merge_commit: "49e87f479c959943fd9bd626abd802dd70280dfe"
changed_modules: [".github"]
main_files: [".github/scripts/test_build_notes.py", ".github/workflows/project-types/flutter/PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml", ".github/workflows/project-types/flutter/PROJECT-FLUTTER-ANDROID-SELFHOSTED-CICD.yaml", ".github/workflows/project-types/flutter/PROJECT-FLUTTER-ANDROID-TEST-APK.yaml"]
lines_added: 30
lines_deleted: 12
---

# Fixes found by real test builds after #1303 / #1304

## Summary
Applying 4.123.0 to four app repos and running their real test builds found two template bugs.

## Decisions
- **Ruby `"3.4"`, not `3.4.1` (#1317)**: `ubuntu-latest` is `ubuntu-26.04`; setup-ruby has no 3.4.1 build there. A sandbox matrix showed only 3.4.1 on ubuntu-latest fails. Chosen over pinning `ubuntu-24.04` (what two repos did by hand) so one value works on both images.
- **Nearest base branch (#1318)**: of `develop`, the development branch and the default branch on origin, the one with the fewest commits up to the build commit. `version.yml` can name a branch the issue branch was not cut from (a three-tier repo listed 2120 changes).
- **Change lines cut to 120 characters**: some repos write paragraphs as commit subjects.

## Code pointers
- `.github/scripts/test_build_notes.py` > `pick_base_ref()`, `to_change_line()`, `MAX_CHANGE_LINE_CHARACTERS`, `COMMON_BASE_BRANCHES`
- `ruby-version` in `PROJECT-FLUTTER-ANDROID-{TEST-APK,PLAYSTORE-CICD,SELFHOSTED-CICD}`

## Cautions
- App repos that edited their workflows keep them on update (incoming copies); the Ruby and notes changes had to be applied by hand there.
- Comment-triggered builds run the default-branch workflow file; branch fixes show only with workflow_dispatch on the branch or after merge.

## Verification
- Real runs in the app repos (Firebase distributed, TestFlight uploaded, Xcode 27.2 on xcode-27-arm64); details in the #1317 and #1318 reports.
