# React Native Expo CI/CD

> CI, test builds and store deploys for Expo apps, on GitHub Actions only (no EAS)

---

## Overview

Install with `--type react-native-expo` (or let the wizard detect `app.json` and the `expo` dependency).
In a monorepo, pass the app folder: `--paths "react-native-expo=mobile"`.

Six workflows are installed:

| Workflow | Trigger | What it does |
|---|---|---|
| `PROJECT-REACT-NATIVE-EXPO-CI` | PR and push to `develop` | Install, `tsc --noEmit`, ESLint, Jest (each only when the project has it) |
| `PROJECT-REACT-NATIVE-EXPO-ANDROID-TEST-APK` | Manual, or `@projectops app build` / `apk build` comment | `expo prebuild` > signed APK as a run artifact |
| `PROJECT-REACT-NATIVE-EXPO-IOS-TESTFLIGHT` | Push to `main` (release), manual, or `@projectops app build` / `ios build` comment (test) | `expo prebuild` > signed IPA > TestFlight (release builds can go on to App Store review, see below) |
| `PROJECT-REACT-NATIVE-EXPO-ANDROID-PLAYSTORE-CICD` | Push to `main`, manual | Signed AAB > Play Store internal testing > closed testing |
| `PROJECT-REACT-NATIVE-EXPO-PROJECTOPS-APP-BUILD-TRIGGER` | Issue or PR comment | Starts the test APK and TestFlight builds for the comment's branch |
| `PROJECT-REACT-NATIVE-EXPO-IOS-STORE-QUEUE` | Scheduled (usually every few hours; private repositories schedule every 3 hours), manual | Submits the newest queued iOS build for App Store review once the earlier review ends (no build, ends in seconds when nothing is queued) |
| `PROJECT-REACT-NATIVE-EXPO-IOS-RERUN` | When the iOS workflow ends | Reruns the jobs cancelled because no macOS runner was given and says why (`IOS_RUNNER_MAX_ATTEMPTS`, `IOS_FALLBACK_RUNNER` with `IOS_FALLBACK_XCODE`) |

**`.github/config/store-deploy.json`**: the Android workflow reads `android.promote_closed_testing` (promotion to closed testing) and `wait_for_review`. This pipeline ends at closed testing, so production settings (`deploy_mode`, `production_rollout`, `release_after_approval`) are not applied and a warning names them.

When `version.yml` sets `deploy_trigger_branch`, the two store workflows run on that branch instead of `main`.

## How the builds work

- **No EAS.** `npx expo prebuild` generates `android/` and `ios/` on the runner. Only GitHub Actions minutes are used.
  If you commit the native folders (no prebuild), the workflows build them as they are.
- **Versions.** `version.yml` is the source. `version` goes to `expo.version`, `version_code` goes to
  `expo.android.versionCode` for Play Store releases. The release workflow also keeps `app.json` in sync.
  Test builds and iOS builds use a time-based build number (`build_number.py`), so they never collide.
- **Android signing** is injected with Gradle `-Pandroid.injected.signing.*` properties, so nothing is written into the generated project.
  The test APK falls back to the debug key when no keystore is set.
- **iOS signing.** The team ID is read from the provisioning profile and written to `ios.appleTeamId` before prebuild.
  `ExportOptions.plist` and the Fastfile are generated on the runner (`expo_app.py ios-signing`; the Fastfile is the Flutter TestFlight wizard template,
  one source for both stacks), then the same archive, number check, upload and retry logic as the Flutter workflows runs (`ios_release.py`).
- **App Store deploy mode (#1631).** Same names as the Flutter iOS workflow, for **release builds only** (push to `main`, or a manual run with `mode: release`):
  `store_only` (default, up to TestFlight) / `store_prepare` (App Store Connect version ready, a person presses submit) / `store_submit` (submits for review).
  Set it with the manual run input `deploy_mode`, `.github/config/store-deploy.json` (`"ios": {"deploy_mode": ...}`) or the repository variable `IOS_DEPLOY_MODE`.
  The manual run input is `default` unless a person picks a mode, so an automatic release follows the config file. A push or an automatic release is lowered to `store_only` unless the config file sets `ios.auto_submit_on_push` (#816). Test builds (comment, `mode: test`) always stop at TestFlight.
  `STORE_RELEASE_MODE` (`auto`/`manual`, who releases after approval) works as in the [Flutter guide](./flutter-cicd-overview.md#release-mode-store_release_mode).
  A version already in review follows the [`store.review_policy`](./flutter-cicd-overview.md#version-in-review-storereview_policy) rules (#1644): a review that has not started is cancelled and the new version submitted;
  a review in progress, or a first release, is left alone and the build is queued until `PROJECT-REACT-NATIVE-EXPO-IOS-STORE-QUEUE` (usually every few hours) submits the newest one when the review ends.
  The manual run input `store_review` changes that for one run.
  The store "What's New" text is the version's changelog (the manual run input `whats_new_override` replaces it for that run).
- **Package and bundle ID** come from the resolved app config (`npx expo config`, so `app.config.js` works too).

## GitHub Secrets

Names are the same as the Flutter workflows, so switching stacks keeps the setup.

| Secret | Used by | Required |
|---|---|---|
| `RELEASE_KEYSTORE_BASE64` | Play Store, test APK | Play Store: yes. Test APK: no (debug key) |
| `RELEASE_KEYSTORE_PASSWORD`, `RELEASE_KEY_ALIAS`, `RELEASE_KEY_PASSWORD` | Play Store, test APK | With the keystore |
| `GOOGLE_PLAY_SERVICE_ACCOUNT_JSON_BASE64` | Play Store | Yes |
| `APPLE_CERTIFICATE_BASE64`, `APPLE_CERTIFICATE_PASSWORD` | TestFlight | Yes |
| `APPLE_PROVISIONING_PROFILE_BASE64` | TestFlight | Yes (App Store profile for the bundle ID) |
| `APP_STORE_CONNECT_API_KEY_ID`, `APP_STORE_CONNECT_ISSUER_ID`, `APP_STORE_CONNECT_API_KEY_BASE64` | TestFlight | Yes |
| `IOS_BUNDLE_ID` | TestFlight | No (overrides `expo.ios.bundleIdentifier`) |
| `ENV_FILE` | All builds | No (written to the app's `.env`) |
| `GOOGLE_SERVICES_JSON`, `GOOGLE_SERVICE_INFO_PLIST` | Android, iOS builds | No (Firebase) |
| `FIREBASE_SERVICE_ACCOUNT_JSON_BASE64` | Test APK | No (Firebase App Distribution upload, with the repo variable `FIREBASE_APP_ID`) |

Optional repository variables: `NODE_VERSION`, `JAVA_VERSION`, `XCODE_VERSION`, `IOS_RUNNER` (default `xcode-27` = iOS 27 SDK, `macos-26` for Xcode 26),
`IOS_DEPLOY_MODE` (`store_only` default), `STORE_RELEASE_MODE` (`auto` default),
`ANDROID_PROMOTE_TO_CLOSED_TESTING` (default `true`), `ANDROID_CLOSED_TESTING_TRACK` (default `alpha`),
`ANDROID_RELEASE_STATUS` (`completed` or `draft`), `ANDROID_PACKAGE_NAME`, `FIREBASE_APP_ID` and `FIREBASE_TESTER_GROUP` (default `testers`) for the test APK upload. Tester notes follow the same layout as the Flutter test builds ([tester notes](./flutter-test-build-trigger.md#tester-notes-firebase-testflight)).

## First-time setup

1. **Play Console:** create the app and upload one AAB by hand (the API cannot upload to an app with no package bound yet).
   While the app is still a draft, Play accepts only draft releases: the upload retries as a draft with a warning
   (set `ANDROID_RELEASE_STATUS=draft` to skip the first attempt).
2. **App Store Connect:** create the app record for the bundle ID, an App Store provisioning profile and an API key.
3. Register the secrets above, for example with `/pro-github secrets set`.
4. Build once from an issue comment: `@projectops app build <branch>`.

## Release gate

`metadata.template.options.release_gate.workflow` in `version.yml` works here too: the Play Store workflow and the
release builds of the TestFlight workflow call your reusable workflow first and stop when it fails. Test builds (comment
or manual `mode: test`) are not gated. Setup, the emergency bypass (`RELEASE_GATE_BYPASS_REASON`) and the warnings are
described in [Flutter CI/CD overview](./flutter-cicd-overview.md#release-gate-before-a-store-upload-release_gateworkflow).

## Launch check before the upload

The release AAB is launched on an emulator before the Play upload, and a crashing app is not uploaded. Verdicts and the off switch are the same as in [Launch check before the store upload](./flutter-cicd-overview.md#launch-check-before-the-store-upload-android_smoke_test).

## Notes

- `expo lint` is not called: on some SDKs it rejects ESLint 9. CI runs `npx eslint .` when an ESLint config exists.
- Native builds for four ABIs take long on hosted runners. The Play Store job allows 90 minutes;
  the test APK builds `arm64-v8a` only (`ANDROID_ARCHITECTURES` in the workflow env).
- `react-native` (bare, without Expo) has no app workflows yet; only version sync is installed.

The checks that keep wrong settings out of the store (`public.env`, `store-guard.json`) are the same as in the [Flutter CI/CD overview](flutter-cicd-overview.md#keeping-wrong-settings-out-of-the-store).
