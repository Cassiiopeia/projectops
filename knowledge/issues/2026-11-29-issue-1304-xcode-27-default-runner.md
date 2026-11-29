---
type: issue-knowledge
id: "issue-1304"
title: "iOS jobs default to the xcode-27 runner (ITMS-90725); IOS_RUNNER=macos-26 is the way out for apps without UIScene"
created: 2026-11-29
topics: ["workflows", "ios", "xcode"]
status: active
related: ["[[issue-1232]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1304"
pr: 1305
pr_url: "https://github.com/Cassiiopeia/projectops/pull/1305"
deploy_version: "4.123.0"
commits: ["be7e268e"]
capture_mode: "issue-end"
captured_at: "2026-11-29T23:23:34+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.122.1"
build_number: 654
issue: 1304
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1304"
commit_base: "450b6a8ce90edf9760c8476e09d70f9a943dcc7f"
commit_head: "be7e268ebf1caccce8fc647a278b1e8dd0591e6e"
commit_count: 1
merge_commit: "11483fba1eba6ca3bbebcf24ad5e78a90aded981"
changed_modules: [".github", "docs"]
main_files: [".github/scripts/select_xcode.py", ".github/config/breaking-changes.json", ".github/workflows/project-types/flutter/PROJECT-FLUTTER-IOS-TEST-TESTFLIGHT.yaml", ".github/workflows/project-types/flutter/PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml", "docs/FLUTTER-TEST-BUILD-TRIGGER.md", "docs/en/flutter-test-build-trigger.md", ".github/workflows/project-types/flutter/PROJECT-FLUTTER-CI.yaml", ".github/workflows/project-types/react-native-expo/PROJECT-REACT-NATIVE-EXPO-IOS-TESTFLIGHT.yaml"]
lines_added: 32
lines_deleted: 23
env_or_secret_names: ["IOS_RUNNER"]
---

# Xcode 27 runner by default

## Summary
#1232 added `IOS_RUNNER` but kept `macos-26` (Xcode 26 only) as the default, so repos that never set it kept getting the ITMS-90725 mail on every upload. The default is now `xcode-27` in all 7 iOS jobs.

## Decisions
- **Fix the default, not each repo**: per-repo variables leave new or forgotten repos mailed.
- **Not `feat!`**: UIScene apps keep working; a Flutter app without `UIApplicationSceneManifest` stops at the Xcode step with the fix, instead of uploading an app that quits at launch. Announced as a `warning` in `breaking-changes.json` (`4.123.0`).
- **Expo is safe**: Expo SDK 58 prebuild writes the scene manifest and an `ExpoAppSceneDelegate` SceneDelegate (local prebuild check).

## Code pointers
- `runs-on: ${{ vars.IOS_RUNNER || 'xcode-27' }}` in FLUTTER-CI, IOS-TESTFLIGHT, IOS-TEST-TESTFLIGHT, REACT-NATIVE-EXPO-IOS-TESTFLIGHT
- `.github/scripts/select_xcode.py` > `check_sdk_requirement()` (UIScene stop, hint text)

## Cautions
- A 26.x `XCODE_VERSION` pin fails on the new runner.
- Some old Flutter repos have no UIScene: after a template update they need migration or `IOS_RUNNER=macos-26`.

## Verification
- Real Actions run: the template `runs-on` resolved to `xcode-27`, `select_xcode.py` picked Xcode 27.2 and passed the SDK check.
- App repo variables checked by API; the Expo repo without one was set to `xcode-27`.
