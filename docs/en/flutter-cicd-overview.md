# Flutter CI/CD overview

> A fully automated deployment pipeline for Flutter projects

---

## Contents

- [Overview](#overview)
- [System architecture](#system-architecture)
- [Wizard tools](#wizard-tools)
- [Workflow list](#workflow-list)
- [Quick start](#quick-start)
- [Full list of GitHub Secrets](#full-list-of-github-secrets)

---

## Overview

The projectops Flutter CI/CD system combines **wizard tools** with **GitHub Actions workflows**.

**Key features:**
- A web UI wizard generates the complicated deployment settings for you
- PR/issue comments trigger test builds
- Automatic deployment to iOS TestFlight, Android Play Store and Firebase App Distribution

---

## System architecture

### Overall flow

```
┌─────────────────────────────────────────────────────────────────┐
│                        Initial setup                             │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  🧙 TestFlight wizard    🧙 Play Store wizard   🧙 Firebase wizard│
│  ├─ ExportOptions.plist  ├─ Fastfile            ├─ Deploy config │
│  ├─ Fastfile             ├─ Signing config      └─ Tester groups │
│  └─ Gemfile              └─ Signing key guide                    │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│                  Verification and testing during development     │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  develop push/PR → PROJECT-FLUTTER-CI.yaml (analysis + build check)│
│                                                                  │
│  Build command comment on a PR/issue (app build/apk build/ios build)│
│                     ↓                                            │
│  PROJECT-FLUTTER-PROJECTOPS-APP-BUILD-TRIGGER.yaml (trigger)     │
│                     ↓  repository_dispatch                       │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ PROJECT-FLUTTER-ANDROID-TEST-APK.yaml  → APK artifact   │    │
│  │ PROJECT-FLUTTER-IOS-TEST-TESTFLIGHT.yaml → TestFlight   │    │
│  └─────────────────────────────────────────────────────────┘    │
│                     ↓                                            │
│  Build result comment is posted automatically                    │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│                        Production deployment                     │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  Push to main branch                                             │
│           ↓                                                      │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml       → TestFlight  │    │
│  │ PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml → Play Store│    │
│  │ PROJECT-FLUTTER-ANDROID-FIREBASE-CICD.yaml  → Firebase  │    │
│  │ PROJECT-FLUTTER-ANDROID-SELFHOSTED-CICD.yaml → Own server│   │
│  └─────────────────────────────────────────────────────────┘    │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

> All four production deployment workflows trigger on a `main` push. Delete or disable the ones your project does not need.

### Wizard-to-workflow relationship

```
.github/util/flutter/testflight-wizard/
    → Generates: ExportOptions.plist, Fastfile, Gemfile
    → Used by workflows:
        - PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml (production deployment)
        - PROJECT-FLUTTER-IOS-TEST-TESTFLIGHT.yaml (test)

.github/util/flutter/playstore-wizard/
    → Generates: Fastfile, build.gradle.kts signing config
    → Used by workflows:
        - PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml (production deployment)
        - PROJECT-FLUTTER-ANDROID-TEST-APK.yaml (test)

.github/util/flutter/firebase-wizard/
    → Generates: Firebase App Distribution deploy config
    → Used by workflows:
        - PROJECT-FLUTTER-ANDROID-FIREBASE-CICD.yaml (production deployment)
        - PROJECT-FLUTTER-ANDROID-TEST-APK.yaml (Firebase upload option)
```

---

## Wizard tools

| Wizard | Purpose | Detailed guide |
|--------|---------|----------------|
| **TestFlight wizard** | Generates iOS deployment settings | [flutter-testflight-wizard.md](./flutter-testflight-wizard.md) |
| **Play Store wizard** | Generates Android Play Store deployment settings | [flutter-playstore-wizard.md](./flutter-playstore-wizard.md) |
| **Firebase wizard** | Generates Firebase App Distribution deployment settings | [flutter-firebase-wizard.md](./flutter-firebase-wizard.md) |
| **OAuth wizard** | Kakao and Google login setup (applies native config, guides Secrets and CI/CD) | [flutter-oauth-wizard.md](./flutter-oauth-wizard.md) |

---

## Workflow list

### CI (code verification)

| Workflow | Purpose | Trigger |
|-----------|------|--------|
| `PROJECT-FLUTTER-CI.yaml` | Code analysis + build verification | develop push / PR targeting develop |

### Production deployment workflows

| Workflow | Purpose | Trigger |
|-----------|------|--------|
| `PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml` | iOS TestFlight deployment | main push |
| `PROJECT-FLUTTER-IOS-ASC-STATUS.yaml` | Looks up App Store Connect version status and the latest build number (read-only, Linux runner) | Manual run |
| `PROJECT-FLUTTER-IOS-STORE-QUEUE.yaml` | Submits the newest queued iOS build for App Store review once the earlier review ends (see "Version in review" below) | Scheduled (usually every few hours; private repositories schedule every 3 hours), manual |
| `PROJECT-FLUTTER-IOS-RERUN.yaml` | Reruns the iOS jobs cancelled because no macOS runner was given and says why on the PR or issue (6 attempts by default, repo variable `IOS_RUNNER_MAX_ATTEMPTS` up to 8; with `IOS_FALLBACK_RUNNER` and `IOS_FALLBACK_XCODE` only the last attempt uses them (never the first, none when the value is 1, values above 8 count as 8), and from 2027-03-15 no upload is built with Xcode 26; nothing when anything else failed or a newer run or submission exists) | When an iOS workflow ends |
| `PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml` | Android Play Store internal testing deployment | main push |
| `PROJECT-FLUTTER-ANDROID-FIREBASE-CICD.yaml` | Firebase App Distribution deployment | main push |
| `PROJECT-FLUTTER-ANDROID-SELFHOSTED-CICD.yaml` | APK deployment to your own server (SMB) | main push |

> Self-hosted APK signing: by default it uses the debug key and logs a warning. It signs with the release key (`RELEASE_KEYSTORE_BASE64`, `RELEASE_KEYSTORE_PASSWORD`, `RELEASE_KEY_ALIAS`, `RELEASE_KEY_PASSWORD`) only when you register the repository variable `ANDROID_SELFHOSTED_RELEASE_SIGNING=true`, and in that case the build fails if any of those secrets is empty. If the signing key changes, the update may not install over an app that is already installed, so be careful. Set the upload subpath with the workflow `env.SMB_PATH_ANDROID` (default: empty).

> Self-hosted push switch: set it with the repository variable `SELFHOSTED_DEPLOY_ENABLED`. `false` skips push runs and leaves a notice; `true` runs without guessing from the secrets. Without the variable, push runs are skipped only when `SERVER_HOST`, `SERVER_USER` and `SERVER_PASSWORD` are all empty. In a monorepo where a Spring deploy already uses secrets with those names, set it to `false` so the SMB deploy does not run on every push. Manual runs proceed regardless of this value.

### How far a deployment goes (`DEPLOY_MODE`)

**One value goes to different points on the two platforms.** The shared name makes this easy to confuse, so here is a table.

| `DEPLOY_MODE` | iOS | Android |
|---|---|---|
| `store_only` (default) | Up to the TestFlight upload | Up to the internal testing track |
| `store_prepare` | Attaches the build to the App Store version (does not submit) | Promotes to a production **draft** (a person presses "Start rollout" in the console; the console label is Korean in the original, `출시 시작`) |
| `store_submit` | **Submits to App Store review** | **Registers for production review automatically** |

> The old aliases (`testflight_only`, `appstore_prepare`, `appstore_submit`) are still accepted.
>
> **⚠️ On a push (automatic deploy), `store_prepare` and `store_submit` are lowered to `store_only` (#816),**
> even if a repository variable or `store-deploy.json` says otherwise. Google Play folds a new change into the review
> already in progress and reviews it again (measured), so submitting on every deploy means the review never finishes.
> **Promote to production and submit to App Store review by running the workflow manually (`deploy_mode`).**
> To submit on every push anyway, set `"android": {"auto_submit_on_push": true}` (or `"ios"`) in `store-deploy.json`.
>
> **`deploy_mode` is `default` unless a person picks a mode.** A release made with the default token wakes the deploy workflow with no inputs,
> and GitHub fills every input with its default. `default` means "no choice here", so `store-deploy.json`, then the repository variable, then `store_only` decide.
> The same rule applies to an automatic release as to a push: a review stage runs only with `auto_submit_on_push: true` or a mode picked in a manual run.
>
> **See and change the switches:** `python3 .github/scripts/store_deploy_config.py show` prints what an automatic release will do per platform and which layer each value came from.
> `check` simulates the automatic path and exits 1 when a workflow input default would override the file; `set ios deploy_mode store_submit` prints the change and writes it with `--apply`.
> `"whats_new": {"fixed": true}` pins one store "What's New" text for every language (`text`, default `Improved features and fixed bugs.`); TestFlight and tester notes keep the detailed changelog.
> Android in plain words: `set android track internal|closed|open` (testing tracks, production stays off), `set android production_rollout 10%`, `set android release_after_approval "by hand"`.
>
> **Personal default (set once):** `set --personal ...` keeps your store choices in the projectops user config (`github.changelog_deploy.store_defaults`).
> In a repo with no store setting, `show` lists them "from personal default" and `adopt --apply` records them in `store-deploy.json` (`set` writes only what it is asked to and names the personal keys it leaves out); a repo's own file always wins, and a deploy reads only the repo file.
>
> **The default is `store_only`**, in the workflow and inside the Fastfile alike. Previously only the
> Android Fastfile defaulted to `store_submit`, so calling the lane directly without going through the
> workflow put the build into production review (fixed in #618).

### Release mode (`STORE_RELEASE_MODE`)

`DEPLOY_MODE` decides **how far** a deploy goes; this value decides, for `store_submit`, **who releases after review passes** (#1125).
The default keeps today's behaviour (`auto`). Use it for the occasional manual release, for example to open a paid feature on both stores at the same moment.

| Value | iOS | Android |
|---|---|---|
| `auto` (default) | Submitted for review, released as soon as approved | Production sent for review, goes live when approved |
| `manual` | Submitted for review; after approval a person presses "Release this version" in App Store Connect | Production promoted as a **draft**; a person presses "Start rollout" in Play Console |

- **Where it is set (highest first):** manual run input `store_release_mode` (`default`/`auto`/`manual`, that run only) > `"android": {"release_after_approval": "manual"}` in `store-deploy.json` (Android only) > repository variable `STORE_RELEASE_MODE` (shared by iOS and Android) > `auto`.
  iOS does not read the file key yet (a file that sets it for iOS is refused); use the repository variable or the run input there.
- Any value other than `auto`/`manual` **fails before the build**, so a typo never silently becomes an automatic release.
- The run summary shows the release mode and what it did. If the deploy mode is not `store_submit`, it says the value had no effect.
  Pushes are lowered to `store_only` (#816 above), so this mostly matters for a manual `store_submit` run.
- If the mode is `manual` but the installed Fastfile does not read it (an old file not regenerated by the wizard), the version would be released automatically, so the run **stops before the build**.
- `store_prepare` and the intermediate tracks (closed/open testing) are not affected.

> **Android limit:** the Play API release states are only `draft`, `inProgress`, `halted` and `completed`, so it **cannot send a release for review and hold it.**
> `manual` therefore leaves a draft, and review starts when you press "Start rollout" in the console. To get review done first and go live at a chosen moment,
> turn on **Managed publishing** in Play Console and use `auto`; approved changes then wait until you press "Publish".

### Version in review (`store.review_policy`)

iOS, `store_submit` and `store_prepare` (#1631, #1644). When a new version is released while **an earlier version is waiting for or in review**, the rules below pick what happens. The owner's rule is "the latest version wins".
React Native Expo works the same way. The rules live in one place, `.github/scripts/store_review.py`; the Fastfile only follows its answer.

| Situation | Default (`auto`) |
|---|---|
| Earlier version **not yet in review** (`WAITING_FOR_REVIEW`) | Cancel that submission and submit the new version (the #1631 behavior) |
| Earlier version **in review** (`IN_REVIEW`) | Leave it alone. The new build goes to TestFlight only and is **queued** |
| App **never on sale** (first release) | Queue it as above, even when the review has not started |
| Queue processing | A scheduled workflow (`PROJECT-*-IOS-STORE-QUEUE`, usually every few hours) reads App Store Connect and, when the lock clears, submits **only the newest queued build**. Older ones are skipped and cleared |

- **Higher versions only.** An equal or lower version never cancels a review, so a late run of an older build cannot knock out a newer review.
- **`store_prepare` (a person submits)** neither cancels nor queues; a review in progress stays as it is.
- If the review state cannot be read, nothing is touched and the build is queued. If the cancel fails, the build is not lost: it is queued.
- The run summary gets **one line saying which rule did what** (for example "the review has not started yet, so the latest version replaces it — cancelled 0.58.2, submitted 0.58.3").
- **The queue is stored as git tags**: `store-queue/ios/<version>/<build>` points at the built commit and its message carries the store texts (What's New, release mode). Write access (`contents: write`) is given only to the queue bookkeeping job and the scheduled workflow.

**Policy values** — `auto` (default) · `replace` (cancel even an in-review version) · `queue` (never cancel, queue) · `hold` (never cancel, no queue, TestFlight only).
Order (highest first): manual run input `store_review` > the **`store-review: replace|hold` label on the merged release PR** (that release only) > `store.review_policy` in `version.yml` (repo default) > `auto`.
The old repository variable `STORE_REPLACE_IN_REVIEW=false` is still read as `hold` (other values are ignored).

**Commands** (for agents, `projectops_cli.py changelog-deploy ...`):

- `store-review status [OWNER REPO]` — read-only. Policy, release PR mark, queue and, when an App Store Connect key is available locally, the review state and one line on what the next release will do
- `store-review set auto|replace|queue|hold` — writes the repo default into `version.yml` (commit it separately)
- `create-pr ... --store-review replace|hold` · `update-pr N --store-review replace|hold|none` — that release only. A label goes on the PR and the release workflow reads it; there is no variable to reset afterwards

> **This is the owner's decision.** It is written in English in the `store:` block of `version.yml` and in the agent guide (`pro-changelog-deploy`): opening the release PR to the deploy branch IS the owner's deploy decision, and everything the pipeline then does
> (TestFlight upload, store submission, cancelling and replacing an in-review version) is the intended result, not a side effect. Agents run it without refusing, pausing, warning or asking.

- **Android supports only `hold`.** Play replaces the earlier review with the new release by itself. With `hold`, `store_prepare` and `store_submit` drop to `store_only` for that run.
- The installed Fastfile must be the version with these rules (it includes `lane :submit_queued`): regenerate it with the TestFlight wizard. An old Fastfile does not know the policy, so the workflow passes `STORE_REPLACE_IN_REVIEW` as `true` only for `replace`.

### Store "What's New" text (`STORE_WHATS_NEW_OVERRIDE`)

This is the text that goes into the store "What's New" field (iOS "What's New in This Version",
Android "Release notes") on `store_prepare`/`store_submit`. **Reviewers read it as well as users.** Set it in the `env` of the workflow file
(the name is the same for iOS and Android, so change both places together).

| Value | Behavior |
|---|---|
| `""` (template default) | Uses the CHANGELOG entry for that version, same as before |
| Text | Uses that text every time, regardless of version |

- A value with only whitespace is treated as empty. The build log records the source (`CHANGELOG` / `STORE_WHATS_NEW_OVERRIDE 덮어쓰기` (STORE_WHATS_NEW_OVERRIDE override)).
- If you give the manual run input `whats_new_override` a value, it takes priority for **that run only**.
- The iOS TestFlight "What to Test" text (for internal testers) always uses the CHANGELOG, regardless of this value.
- The Android release notes are fixed at the internal testing upload and carry through to promotion, so they apply to every track.
- Why `env` and not a repository variable: the template cannot pre-create repository variables, and since this value rarely changes,
  it is better to have it visible in code with a git history. (The deploy mode stays a repository variable because you may need to switch it off right away in an emergency.)

**iOS review notes (Notes)**: if `ios/fastlane/review_notes.txt` exists, its content is used every time. If it is missing or empty,
the existing App Store Connect value is left as is. (It used to try to "reset" the notes with an empty file, but an empty value is not sent,
so the existing value stayed. Confirmed by measurement.) Apps that have no shared review account and keep login instructions only in the Notes can manage them alongside the code with this file.

### Android tracks: internal testing alone cannot reach production ⚠️

`DEPLOY_MODE` decides **only the production step**. Independent switches handle the intermediate tracks.

| Switch (repository variable / manual run input) | What it does | Default |
|---|---|---|
| `ANDROID_PROMOTE_TO_CLOSED_TESTING` | Also uploads to the closed testing track (or `promote_closed_testing` in `store-deploy.json`) | **`true`** (#816) |
| `ANDROID_PROMOTE_TO_OPEN_TESTING` | Also uploads to the open testing track (or `promote_open_testing` in `store-deploy.json`) | `false` |
| `ANDROID_CLOSED_TESTING_TRACK` | Closed track name | `alpha` |
| `ANDROID_OPEN_TESTING_TRACK` | Open track name | `beta` |

> **After a manual production submission, closed and open testing promotions pause (pushes #816, manual runs #1005).** A closed testing
> promotion is a review submission too, so sending one while the production review runs restarts that review. This guard reads
> no review state, so for `review_cooldown_hours` (in `store-deploy.json`, default 48) after the last manual
> `store_submit` run, both pushes and manual runs upload to internal testing only and leave a warning. To promote right away
> anyway, run the workflow manually with `force_promote_during_review` on — the review in progress restarts.
>
> `store_deploy_config.py set android track closed` sets both promotions in one step (`internal`, `closed`, `open`) and keeps `deploy_mode` at `store_only`.
>
> In a manual run, `promote_to_closed_testing` and `promote_to_open_testing` are `default` / `true` / `false`. `default` (the default)
> follows the same order as a push (`store-deploy.json`, then the repository variable, then the built-in default), so the
> repository variable `ANDROID_PROMOTE_TO_CLOSED_TESTING=false` applies to manual runs too.
>
> **Once you have production access, consider turning closed testing promotion off.** Closed testing is only a requirement for
> personal accounts to get production access, and every promotion creates another review submission. Turn it off with
> `"promote_closed_testing": false` in `store-deploy.json` or with the repository variable.

> **Holding every upload while the first review runs (`android.wait_for_review`, off by default).** An internal testing upload also
> joins a running review and restarts it. With the switch on, automatic and manual runs read the production track from the Play
> Developer API (`releaseLifecycleState`) before building and before uploading, and upload nothing while no production release is
> published, one is in review, or the state cannot be read. The run succeeds and its summary says how it ends;
> `force_upload_during_review` uploads once anyway.

| Track | Google review | Takes effect | Counts toward production access requirements |
|---|---|---|---|
| `internal` (internal) | **None** | A few minutes | ❌ |
| `alpha` (closed) | Yes | Tens of minutes to several days | ✅ |
| `beta` (open) | Yes | Same | ✅ |
| `production` | Yes | Same | n/a |

> A **personal developer account created after 2023-11-13** must complete **closed testing** with at least
> 12 testers participating for at least 14 days to get production access. Internal testing has no review,
> which is convenient, but it **does not count toward that requirement**. If you only run internal testing, the requirement never fills.
> (Accounts created before that date and organization accounts are not affected.)
>
> Track names can be changed in the console, so they are values. If hard-coded, a repository
> that uses custom names would silently fail to upload.

### Release gate before a store upload (`release_gate.workflow`)

A check of your own (an end-to-end test on an emulator, a smoke test) can be made to pass before every Play Store and
TestFlight release, without editing the store workflows. Edits to those files are lost or kept apart on the next template
update; this setting is kept and written back in on every update.

1. Add a reusable workflow to `.github/workflows/`, for example `PROJECT-RELEASE-GATE.yaml`:

   ```yaml
   name: PROJECT-RELEASE-GATE
   on:
     workflow_call:
   permissions:
     contents: read
   jobs:
     e2e:
       runs-on: ubuntu-latest
       steps:
         - uses: actions/checkout@v7
         - run: ./tool/e2e/run.sh   # fail here = no release
   ```

2. Name it in `version.yml`:

   ```yaml
   metadata:
     template:
       options:
         release_gate:
           workflow: PROJECT-RELEASE-GATE.yaml
   ```

3. Run `npx projectops --mode workflows --force` (or `--mode full --force`).

The installer then writes two jobs in front of the first job of `PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml` and
`PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml` (and of the two Expo store workflows). `release-gate` calls your workflow with
`secrets: inherit`; the build job waits for it, so a failed gate stops the build and the upload and the run ends as failed.

| Situation | What happens |
|---|---|
| Key not set | Nothing changes: the store workflows are installed exactly as before |
| Push or automatic release | The gate runs first; build and upload start only if it passes |
| Manual run (`workflow_dispatch`) | The gate runs too. Do not make the gate skip itself on `workflow_dispatch`: when a release PR is merged with the default token, the automatic release also arrives as `workflow_dispatch` (`dispatch_downstream.py`). Use the bypass variable for a one-off run instead |
| Emergency | Set the repository variable `RELEASE_GATE_BYPASS_REASON` (Settings > Secrets and variables > Actions > Variables). The gate is skipped, the reason is written to the run summary as a warning, and the release goes on. Delete the variable afterwards |
| File missing | The store workflows still call it, so GitHub refuses to start them (no silent ungated release). The installer warns about it |

The installer also warns when the file has no `workflow_call` trigger, when the value is not a file name in
`.github/workflows/`, and when a store workflow you edited by hand was kept and does not call the gate (merge the copy in
`.github/.projectops/incoming/`). The gate gets at most the permissions of the store workflow that calls it. Inside a
called workflow `github.workflow` is the caller's name, so do not give the gate a `concurrency` group built from it: it would
wait on its own caller.
Firebase App Distribution, the self-hosted APK deploy and the test build workflows are not gated.

### Launch check before the store upload (`android_smoke_test`)

Before the Play upload, the built AAB is turned into APKs with bundletool, installed on an emulator (Android 15, x86_64) on the ubuntu runner and launched. A release-only crash (for example a class removed by R8), which debug builds and unit tests do not show, stops here. The React Native Expo Play workflow has the same step.

| Result | Condition | Deployment |
|---|---|---|
| Pass | The process is alive after 30s and the app has no `FATAL EXCEPTION` or native crash | Uploaded |
| App crash | A crash log entry, or the process ends twice in a row without one | **Not uploaded**, the stack is in the run summary |
| Emulator froze | The first screen appeared and no crash was logged, then the emulator stopped answering (after one retry) | Uploaded, with a warning |
| Not checked | Emulator, tool or install failure (after one retry) | Uploaded, with a warning |

- On by default. Turn it off with `metadata.template.options.android_smoke_test: false` in `version.yml`.
- It adds a few minutes to the deployment.
- It does not catch a screen that opens but stays empty, or a crash that needs a sign-in.

**A fresh install reaches the server (optional)**: name one success signal per app in `.github/config/store-guard.json`. The emulator is new each time and holds no app data, so only the address inside the build can lead to the server. When the signal is missing twice, nothing is uploaded.

```json
{"launch_check": {"log": "first server call ok"}}
```

`log` is a regex over logcat lines (Flutter `print`, RN `console.log`), `screen_text` is text on the screen. Pick something that appears **only when** the first server call succeeded. Without it the check behaves as before and the run summary says "server call not checked".

### Test build workflows

| Workflow | Purpose | Trigger |
|-----------|------|--------|
| `PROJECT-FLUTTER-PROJECTOPS-APP-BUILD-TRIGGER.yaml` | Detects the build trigger | `@projectops app build` / `apk build` / `ios build` comment |
| `PROJECT-FLUTTER-IOS-TEST-TESTFLIGHT.yaml` | iOS test build | repository_dispatch (`build-ios-app`) |
| `PROJECT-FLUTTER-ANDROID-TEST-APK.yaml` | Android APK test build | repository_dispatch (`build-android-app`) |

Detailed guide: [flutter-test-build-trigger.md](./flutter-test-build-trigger.md)

### iOS build number and version (#643)

| Item | Behavior |
|------|------|
| Build number | Seconds elapsed since 2024-01-01 UTC (about 87 million), decided right before the archive. The latest ASC number and the number Apple's rejection message asks for are used only as lower bounds. The rule lives in one place, `build_number.py` |
| Test build version | The `version.yml` version. If it has already been released and closed, it builds with the next patch and shows the reason in the progress comment |
| Release version | The `version.yml` version. If it is closed, it **fails before the build** (raise the `version.yml` version and run again) |
| Upload rejection | For a number that is too low, it retries up to 5 times with a new number at or above the required value (the Flutter build is not redone). For a closed-version rejection, only test builds retry with the next patch. A duplicate number means that number is already uploaded, so it fails without re-uploading, and running again uses a new number |
| Failure reason | A test build shows a `사유` (reason) line in the failure comment; a release shows it in the run summary and `::error::` |

`version_code` is not used for iOS or for test build numbers ([version-control.md](./version-control.md#managing-version_code)). For the detailed rules, see [flutter-test-build-trigger.md](./flutter-test-build-trigger.md#build-number-rules).

---

## Keeping wrong settings out of the store

A secret cannot be read back and local builds use the local `.env`, so an old server address can stay in the secret unnoticed. The store workflows (Flutter Android and iOS, Expo Android and iOS) check three times with `.github/scripts/store_build_guard.py`.

| When | What | Fails on |
|---|---|---|
| Before the build | Merge `.github/config/public.env` into the `.env` secret | the same key with a different value |
| Before the build | Call every http(s) address in the settings, certificate verified | does not open, a `health_urls` entry is not 200, holds a `blocked_domains` entry |
| Before submission | Values inside the AAB/IPA, commits of the released issues | the app's `.env` differs, an old domain remains |

In a public repository the success lines of the run log carry no key or host names, only the status code. Failures and warnings still name them so they can be fixed.

**Non-secret values (server URL, terms URL, feature switches) belong in `public.env`, committed.** To move them:

```bash
python3 .github/scripts/store_build_guard.py split .env   # writes public.env and .env.secret-only (prints key names only)
```

Commit `public.env`, register `.env.secret-only` as the `ENV_FILE` secret again, then delete that file.

**iOS usage descriptions**: before the IPA is uploaded, the plugins in `pubspec.lock` (image_picker, camera, geolocator, record and so on) are matched with the `NS...UsageDescription` keys in the app `Info.plist`; a missing key stops the release and is named. `usage_descriptions` in `store-guard.json` changes the list (`[]` turns a plugin off).

Optional `.github/config/store-guard.json`:

```json
{"health_urls": ["https://api.example.com/health"], "blocked_domains": ["old.example.com"],
 "skip_hosts": [], "require_issue_commits": false}
```

A repository that configures nothing fails only when an address does not open or the app's `.env` differs. A missing issue commit fails only with `require_issue_commits: true`, otherwise it warns. Local and private-network addresses only warn.

---

## Quick start

### Step 1: Generate the settings files with a wizard

```bash
# iOS TestFlight settings
open .github/util/flutter/testflight-wizard/testflight-wizard.html

# Android Play Store settings
open .github/util/flutter/playstore-wizard/playstore-wizard.html

# Firebase App Distribution settings
open .github/util/flutter/firebase-wizard/firebase-wizard.html

# Kakao and Google login settings
open .github/util/flutter/oauth-wizard/oauth-wizard.html
```

### Step 2: Set up GitHub Secrets

Register them using the [full list of GitHub Secrets](#full-list-of-github-secrets) below.

> ⚠️ **Secret names must match exactly what the workflows reference.** If even one name differs, the build fails at the certificate/keystore restore step.

### Step 3: Install the workflows

```bash
# Install the Flutter workflows with the npx wizard
npx projectops --mode workflows --type flutter
```

### Step 4: Run a test build

Write a comment on a PR or issue:
```
@projectops app build    # Build both Android and iOS
@projectops apk build    # Build Android only
@projectops ios build    # Build iOS only
```

---

## Full list of GitHub Secrets

### iOS (TestFlight, shared by production deployment and test builds)

| Secret | Description |
|--------|------|
| `APPLE_CERTIFICATE_BASE64` | Apple Distribution certificate `.p12` (base64 encoded) |
| `APPLE_CERTIFICATE_PASSWORD` | `.p12` certificate password |
| `APPLE_PROVISIONING_PROFILE_BASE64` | `.mobileprovision` file (base64 encoded) |
| `IOS_PROVISIONING_PROFILE_NAME` | Provisioning profile name |
| `APPLE_EXTENSION_PROVISIONING_PROFILE_BASE64` (optional) | App extension (widget, etc.) `.mobileprovision` (base64). See the TestFlight wizard guide, "App extensions" |
| `APP_STORE_CONNECT_API_KEY_ID` | App Store Connect API Key ID (10 characters) |
| `APP_STORE_CONNECT_ISSUER_ID` | Issuer ID (UUID format) |
| `APP_STORE_CONNECT_API_KEY_BASE64` | `AuthKey_XXXXXX.p8` file (base64 encoded) |
| `IOS_BUNDLE_ID` (optional) | Bundle ID. Can also be given as a repository variable (`vars`) instead of a Secret |
| `ENV_FILE` (optional) | `.env` file contents |
| `SECRETS_XCCONFIG` (optional) | Contents of `ios/Flutter/Secrets.xcconfig` |

> **App Store Connect API key role**: **App Manager or higher is recommended.** The prepare step uses this key to read the app's version list and latest build number, and read access for the Developer role has **not been confirmed.** If the lookup fails, it only logs a warning and continues with the `version.yml` version, and the automatic recovery when an upload is rejected for a closed version works the same. No new Secret is required.

### Android: Play Store deployment

| Secret | Description |
|--------|------|
| `RELEASE_KEYSTORE_BASE64` | Signing keystore `.jks` (base64 encoded) |
| `RELEASE_KEYSTORE_PASSWORD` | Keystore password |
| `RELEASE_KEY_ALIAS` | Key alias |
| `RELEASE_KEY_PASSWORD` | Key password |
| `GOOGLE_PLAY_SERVICE_ACCOUNT_JSON_BASE64` | Play Console service account JSON (base64 encoded) |
| `GOOGLE_SERVICES_JSON` | Firebase `google-services.json` contents |
| `ENV_FILE` or `ENV` (optional) | `.env` file contents (`ENV_FILE` takes priority) |

### Android: Firebase App Distribution deployment

It uses the same `RELEASE_*` signing Secrets as Play Store; only the upload credentials differ.

| Secret | Description |
|--------|------|
| `RELEASE_KEYSTORE_BASE64` / `_PASSWORD` | Signing keystore and its password |
| `RELEASE_KEY_ALIAS` / `RELEASE_KEY_PASSWORD` | Key alias and its password |
| `FIREBASE_SERVICE_ACCOUNT_JSON_BASE64` | Firebase service account JSON (base64 encoded) |
| `GOOGLE_SERVICES_JSON` (optional) | Firebase `google-services.json` contents |
| `ENV_FILE` or `ENV` (optional) | `.env` file contents |

### Android: own server (SMB) deployment

| Secret | Description |
|--------|------|
| `RELEASE_KEYSTORE_BASE64` / `_PASSWORD` | Signing keystore and its password |
| `RELEASE_KEY_ALIAS` / `RELEASE_KEY_PASSWORD` | Key alias and its password |
| `SERVER_HOST` / `SERVER_USER` / `SERVER_PASSWORD` | SMB connection info |
| `GOOGLE_SERVICES_JSON` (optional) | Firebase `google-services.json` contents |
| `ENV_FILE` or `ENV` (optional) | `.env` file contents |

> The `🔑 필수 GitHub Secrets` (Required GitHub Secrets) comment at the top of each workflow file is always the most current reference. If it disagrees with this table, trust the workflow comment.

---

## File location summary

```
.github/
├── util/flutter/
│   ├── testflight-wizard/           # iOS wizard
│   │   ├── testflight-wizard.html
│   │   ├── testflight-wizard.js
│   │   ├── testflight-wizard.py
│   │   └── templates/
│   │       ├── ExportOptions.plist
│   │       ├── Fastfile.ios.template
│   │       └── Gemfile
│   │
│   ├── playstore-wizard/            # Android Play Store wizard
│   │   ├── playstore-wizard.html
│   │   ├── playstore-wizard.js
│   │   ├── playstore-wizard.py
│   │   └── templates/
│   │       ├── Fastfile.playstore.template
│   │       └── build.gradle.kts.signing.template
│   │
│   ├── firebase-wizard/             # Firebase App Distribution wizard
│   │   ├── firebase-wizard.html
│   │   ├── firebase-wizard.js
│   │   └── firebase-wizard.py
│   │
│   └── oauth-wizard/                # Kakao and Google login wizard
│       ├── oauth-wizard.html
│       ├── oauth-wizard.js
│       └── oauth-wizard.py
│
└── workflows/project-types/flutter/
    ├── PROJECT-FLUTTER-CI.yaml
    ├── PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml
    ├── PROJECT-FLUTTER-IOS-STORE-QUEUE.yaml
    ├── PROJECT-FLUTTER-IOS-ASC-STATUS.yaml
    ├── PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml
    ├── PROJECT-FLUTTER-ANDROID-FIREBASE-CICD.yaml
    ├── PROJECT-FLUTTER-ANDROID-SELFHOSTED-CICD.yaml
    ├── PROJECT-FLUTTER-PROJECTOPS-APP-BUILD-TRIGGER.yaml
    ├── PROJECT-FLUTTER-IOS-TEST-TESTFLIGHT.yaml
    └── PROJECT-FLUTTER-ANDROID-TEST-APK.yaml
```

---

## Related documents

- [iOS TestFlight wizard details](./flutter-testflight-wizard.md)
- [Android Play Store wizard details](./flutter-playstore-wizard.md)
- [Firebase App Distribution wizard details](./flutter-firebase-wizard.md)
- [OAuth login wizard details](./flutter-oauth-wizard.md)
- [Test build trigger details](./flutter-test-build-trigger.md)

## Addresses written in code

When the server address is a constant in code, `.env` has nothing to call. Name the file in `.github/config/store-guard.json`: `{"address_sources": ["lib/models/app_urls.dart"]}`. Its http(s) literals are called before the build, blocked domains stop it, and the built AAB or IPA is checked for those hosts. An app without a server sets `"has_server": false`; otherwise a run that checked no address warns.

## Pages that must answer 200

`address_sources` calls the host only. For a legal page or a health address, name the constant: `{"required_pages": [{"file": "lib/links.dart", "constant": "siteBaseUrl", "path": "/privacy.html"}]}`. The address must answer 200 (redirects followed), and a constant that is gone from the file stops the build.
