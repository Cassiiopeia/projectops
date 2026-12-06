---
type: issue-knowledge
id: "issue-1340"
title: "Test APK resolves the Firebase app id before uploading and never sends a placeholder"
created: 2026-12-06
topics: ["workflows", "firebase", "flutter", "pro-github"]
status: active
related: []
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1340"
{"ok": false, "code": "bad_args", "summary": "unrecognized arguments: --field frontmatter", "next": "brain_cli.py status | collect | setup | connect | install | write | doctor | gaps [options]"}
pr: 1368
pr_url: "https://github.com/Cassiiopeia/projectops/pull/1368"
deploy_version: "4.131.1"
---

# Test APK resolves the Firebase app id before uploading and never sends a placeholder

## Background
The test APK workflow ships `FIREBASE_APP_ID: "{FIREBASE_APP_ID}"`. Repos that set only the Firebase deploy workflow by hand
uploaded the placeholder and got HTTP 400. `continue-on-error` made the failed upload step read `success`.
The first guess (non-ASCII APK file name) was disproved by the reporter: an ASCII name failed the same way.

## Decision
- A `Resolve Firebase app settings` step: this workflow's env, else the same key in `PROJECT-FLUTTER-ANDROID-FIREBASE-CICD.yaml`
  (both must name the same app); unset = empty, `{...}` or `your-firebase-app-id`. Still unset: skip with an error annotation.
- Decide the result from `outcome`, never `conclusion` (continue-on-error rewrites conclusion to success).
- `secrets check` flags template values only when `FIREBASE_SERVICE_ACCOUNT_JSON_BASE64` is registered, so repos without
  Firebase are not marked missing.

## Code pointers
- `.github/workflows/project-types/flutter/PROJECT-FLUTTER-ANDROID-TEST-APK.yaml > Resolve Firebase app settings`
- `skills/pro-github/scripts/pro_github/store_readiness.py > find_unset_firebase_settings()`

## Cautions
- The deploy workflow value is read by line pattern; an expression value (`${{ vars.X }}`) is not resolved.
- `repository_dispatch` runs the default branch definition: verify only after it lands on main.

## Verification
Steps cut from the template ran on real Actions in a temporary sandbox repo: placeholder skip, fallback to the deploy value,
failed upload with `outcome=failure`/`conclusion=success`. A real Firebase upload was not run.
