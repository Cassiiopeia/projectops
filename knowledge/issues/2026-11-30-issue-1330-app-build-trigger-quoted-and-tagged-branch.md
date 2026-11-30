---
type: issue-knowledge
id: "issue-1330"
title: "App build trigger ignores commands in code spans and falls back to the one remote branch with the same YYYYMMDD_#N_ prefix"
created: 2026-11-30
topics: ["workflows", "build-trigger", "branches"]
status: active
related: ["[[issue-1303]]", "[[issue-1317-1318]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1330"
pr: 1332
pr_url: "https://github.com/Cassiiopeia/projectops/pull/1332"
deploy_version: "4.127.0"
issue: 1330
commits: ["eb86f576"]
capture_mode: "issue-end"
captured_at: "2026-11-30T19:48:11+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.126.2"
build_number: 660
commit_base: "25151fe6d029b50785ae0e333c39f03faf417f3b"
commit_head: "eb86f576aeb4a110d3561422f3ccfae54f172215"
commit_count: 1
commits: ["eb86f576a"]
merge_commit: "36cd05248af1debb2c08eda6ae5fccc2e7d58d4e"
changed_modules: [".github"]
main_files: [".github/workflows/project-types/flutter/PROJECT-FLUTTER-PROJECTOPS-APP-BUILD-TRIGGER.yaml", ".github/workflows/project-types/react-native-expo/PROJECT-REACT-NATIVE-EXPO-PROJECTOPS-APP-BUILD-TRIGGER.yaml"]
lines_added: 54
lines_deleted: 10
env_or_secret_names: ["CUSTOM_BRANCH"]
---

# App build trigger: quoted commands and tagged branch names

## Summary
A report comment that quoted the build command in inline code started a build, and the build failed because the trigger looked for the issue helper's branch name while the real branch had been made by pro-github.

## Decisions
- **Two branch names exist for one issue**: the issue helper guide drops the title's type tags (`..._#408_projectops_...`), pro-github keeps them (`..._#408_기능개선_배포_projectops_...`). The owner's own examples use the tagged form, so naming was not changed; the trigger accepts both.
- **Fallback only when the comment named no branch**, and only for exactly one remote branch matching `YYYYMMDD_#N_`; none or several stay a "branch not found" error.
- **Code spans are not commands**: fenced and inline code are removed before matching.

## Code pointers
- `PROJECT-{FLUTTER,REACT-NATIVE-EXPO}-PROJECTOPS-APP-BUILD-TRIGGER.yaml` > steps "Detect build type" and "Check that the branch exists" (output `branchName` used by count, dispatch, log). The two files share one body; change both.

## Cautions
- Comment builds run the default-branch workflow file: repos get this only after the trigger reaches their default branch.
- Until then, reports and comments in those repos must not contain the build command text.
- A brand-new sandbox repo received no issue_comment events; real comment tests were done in an app repo instead.

## Verification
- Real run: quoted comment started no build; a plain build comment found the tagged branch, built, wrote the tester notes and distributed to Firebase testers.
