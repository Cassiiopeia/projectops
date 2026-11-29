---
type: issue-knowledge
id: "issue-1303"
title: "Test build tester notes come from one script (test_build_notes.py) with sections and max_changes options; change list is based on the development branch"
created: 2026-11-29
topics: ["workflows", "firebase", "testflight", "config"]
status: active
related: ["[[issue-1232]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1303"
pr: 1305
pr_url: "https://github.com/Cassiiopeia/projectops/pull/1305"
deploy_version: "4.123.0"
commits: ["327a1b53"]
capture_mode: "issue-end"
captured_at: "2026-11-29T23:23:34+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.122.1"
build_number: 654
issue: 1303
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1303"
commit_base: "be7e268ebf1caccce8fc647a278b1e8dd0591e6e"
commit_head: "327a1b53972b9d88cb82372e73b770af87876fcc"
commit_count: 1
merge_commit: "11483fba1eba6ca3bbebcf24ad5e78a90aded981"
changed_modules: [".github", "docs", "src"]
main_files: [".github/scripts/test_build_notes.py", ".github/workflows/project-types/react-native-expo/PROJECT-REACT-NATIVE-EXPO-ANDROID-TEST-APK.yaml", ".github/workflows/project-types/flutter/PROJECT-FLUTTER-IOS-TEST-TESTFLIGHT.yaml", "docs/FLUTTER-TEST-BUILD-TRIGGER.md", "docs/en/flutter-test-build-trigger.md", ".github/workflows/project-types/flutter/PROJECT-FLUTTER-ANDROID-TEST-APK.yaml", ".github/scripts/i18n/en.json", ".github/scripts/i18n/ko.json"]
lines_added: 449
lines_deleted: 65
env_or_secret_names: ["GITHUB_REPOSITORY", "GITHUB_SERVER_URL", "COMMIT_SHA", "CI_SCRIPTS_DIR", "FIREBASE_SERVICE_ACCOUNT_JSON_BASE64", "FIREBASE_APP_ID", "FIREBASE_APP_ID_VARIABLE", "GITHUB_SHA", "FIREBASE_TESTER_GROUP", "FIREBASE_OUTCOME"]
---

# One layout for test build tester notes

## Summary
Firebase App Distribution and TestFlight test builds showed different notes per repo (template header only, one repo's edited copy with a change list, an Expo repo's own step with the full SHA). One script now owns the layout; workflows only call it.

## Decisions
- **Owner handed over the how ("너추천안대로해줘")**: one script (picked) over more i18n strings per workflow, or copying one repo's bash.
- **Change list base = development branch** for issue branches, default branch when building the development branch, CHANGELOG entry on the default branch. Comparing an issue branch with `main` lists every unreleased develop commit.
- **Script runs from the default branch** (as `ios_release.py`, #1006), because comment builds check out a branch that may not have it yet. Fallback: a fixed English header; notes never fail a build.
- **Limits**: Firebase 4000 characters, TestFlight 4000 UTF-8 bytes; whole change lines dropped, then "and N more".
- **Option** `options.test_build_notes` (`sections`, `max_changes`), by hand, block or inline map, kept on updates.

## Code pointers
- `.github/scripts/test_build_notes.py` > `SECTION_BUILDERS` (a new section is one function), `pick_base_ref()`, `fit_to_limit()`, `read_options()`
- `PROJECT-FLUTTER-ANDROID-TEST-APK` / `PROJECT-FLUTTER-IOS-TEST-TESTFLIGHT` notes steps; `PROJECT-REACT-NATIVE-EXPO-ANDROID-TEST-APK` gained an optional Firebase upload

## Cautions
- Keep text out of workflow steps; it brings the per-repo drift back.
- Expo upload needs `FIREBASE_SERVICE_ACCOUNT_JSON_BASE64` + `FIREBASE_APP_ID` (a repo that wrote its own step used another secret name).
- Expo builds do not fetch the issue title (no title in the dispatch payload).

## Verification
- Real Actions run in a deleted `git-sandboxes` repo with the steps cut from the template YAML: all three notes correct, injection-safe issue title, develop-only commit excluded.
- Not run: a real Firebase upload with the new notes, and the Expo upload end to end.
