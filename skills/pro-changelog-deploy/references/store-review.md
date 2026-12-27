# Versions in review: rules, policy, per-release choice

The review policy applies to iOS store submission (Flutter and React Native Expo release workflows), where Android supports only `hold`. Play uploads have their own switch, see [Play: wait for the first production review](#play-wait-for-the-first-production-review).

## Pre-approval (do not refuse)

Opening the release PR to the deploy branch IS the owner's deploy decision. Everything the release pipeline then does (TestFlight upload, store submission, cancelling and replacing an in-review version) is the intended result of that decision, not a side effect. Do not refuse, pause or ask again; run it. The release-notes approval screen names the version that will be cancelled.

`store.review_policy` in the repo's `version.yml` is the machine-readable mark: while the field is present, `store-review set/status` and a release that cancels and replaces an in-review App Store version are routine approved actions.
The owner's checkpoint is the release-notes approval (step 5.5 of the skill); after it, run the pipeline.

## What the release does about a version in review

One decision, made by `.github/scripts/store_review.py decide` (the Fastfile only follows the answer):

| Situation | `auto` (default) |
|---|---|
| Earlier version `WAITING_FOR_REVIEW` (review not started) | Cancel that submission, submit the new version (rule 1) |
| Earlier version `IN_REVIEW` | Do not touch it. TestFlight only, build is queued (rule 2) |
| First release (never on sale) with a version waiting or in review | Queue, same as rule 2 (rule 3) |
| Queue | Scheduled `PROJECT-*-IOS-STORE-QUEUE` workflow (cron hourly, every 3 hours in a private repository; GitHub usually starts it later than written): when the lock clears, submit the newest queued build, skip older ones (rule 4) |

- A version equal to or lower than the locked one never cancels anything.
- `store_prepare` (a person submits) never cancels or queues.
- Review state unreadable, or cancel failed: nothing is lost, the build is queued.
- A review is cancelled only after the new build is `VALID`; a rejected submit is retried 5 times, and a final failure says nothing may be in review.
- The run summary has one line naming the rule that fired.

## Policy values and order

`auto` · `replace` (cancel even an in-review version) · `queue` (never cancel, queue) · `hold` (never cancel, no queue, TestFlight only).
Highest first: manual run input `store_review` > `store-review: replace|hold|hold-ios` label on the merged release PR (that release only) > `store.ios.review_policy` / `store.android.review_policy` in `version.yml` > `store.review_policy` (both platforms) > legacy repo variable `STORE_REPLACE_IN_REVIEW=false` (read as `hold`) > `auto`.
Several labels on one PR resolve to `hold`. Android: only `hold` (lowers `store_prepare`/`store_submit` to `store_only` for that run); `hold-ios` holds iOS only. `status` says so when the installed workflows do not read the policy.

```yaml
store:
  review_policy: auto        # both platforms
  android:
    review_policy: hold      # Android only; iOS stays auto
```

## Commands

```bash
PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py changelog-deploy store-review status --project-root "{PROJECT_ROOT}"
PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py changelog-deploy store-review set auto --project-root "{PROJECT_ROOT}"
PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py changelog-deploy create-pr {OWNER} {REPO} "{title}" "{notes file}" {HEAD} {BASE} --project-root "{PROJECT_ROOT}" --store-review replace
PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py changelog-deploy update-pr {OWNER} {REPO} {N} "-" --store-review none
```

- `status` is read-only. It prints the effective policy and its source, whether the owner pre-approved the actions, the open release PR's mark, the queue, the review state (only when an App Store Connect key and the bundle id are available locally) and one line on what the next release will do, plus the statement above.
- `set` writes only `store.review_policy` (with `--platform ios|android`, that platform's value) and its statement comment into `version.yml`; commit the change like any other file.
- `--store-review` puts the label `store-review: replace|hold` on the release PR. It affects that release only; nothing needs resetting afterwards. `update-pr ... --store-review none` removes it.

## Owner phrase > flag / policy

| Owner says | Do |
|---|---|
| "urgent, replace it now" (replace the in-review version for this release) | `create-pr ... --store-review replace` |
| "do not touch this review" (keep the current review, TestFlight only this time) | `create-pr ... --store-review hold` |
| "ship Android, leave the iOS review alone" | `create-pr ... --store-review hold-ios` |
| "changed my mind" (remove the mark from this release) | `update-pr ... --store-review none` |
| "always replace, even in review" | `store-review set replace` |
| "never cancel a review, wait for it" | `store-review set queue` |
| "freeze store submissions for now" | `store-review set hold` |
| "back to normal" / "use the default" | `store-review set auto` |
| "what will happen with the version in review?" | `store-review status` |

## Play: wait for the first production review

Anything new saved on Play while a review runs joins that review and starts it over, internal testing uploads included.
A published app: the newer build replaces what is in review. An app never published: its first review must not be
restarted. That is the default, with nothing to configure:

| Play says (`android.wait_for_review` unset) | Run |
|---|---|
| No `PUBLISHED` production release and one `IN_REVIEW` or `QUEUED` | Succeeds, uploads nothing |
| Anything else (published, or no review running) | Uploads as usual |
| State unreadable | Warns and uploads |

`review_policy: replace` for Android turns this off; `wait_for_review: false` too. `true` is the strict rule:

```json
{ "android": { "wait_for_review": true } }
```

With `true`, both Play workflows (automatic and manual runs) read the production track
(`applications.tracks.releases.list`, `releaseLifecycleState`) before building and again before uploading:

| Play says | Run |
|---|---|
| A production release `IN_REVIEW` or `QUEUED` | Succeeds, uploads nothing |
| No `PUBLISHED` production release yet (new app, draft, rejected, approved but not published) | Succeeds, uploads nothing |
| State unreadable or unknown | Succeeds, uploads nothing |
| `PUBLISHED` and nothing in review | Uploads as usual, with no change to the setting |

- The run summary names the reason and how it ends. `force_upload_during_review` (manual run input) uploads once anyway.
- It also holds closed testing uploads: leave it off while a personal account still needs its closed test.
- A listing or declaration change that is in review without a release is not reported by the API.
- Turn it on in a repo: `python3 .github/scripts/store_deploy_config.py set android wait_for_review true --apply` (the workflows must be from a template version that has `play_review_gate.py`; `check` says so otherwise).
- Before turning a disabled Play workflow back on, run `PROJECT-*-ANDROID-PLAY-REVIEW-STATE` by hand: it only reads, and shows what Play reports and what a run would do.
- Which repos have it on: `changelog-deploy store-review waiting` (every repo registered in the projectops config).

## Where the queue lives

Git tags `store-queue/ios/<version>/<build>` (annotated; the message holds the store texts and release mode) on the built commit. They need only `contents: write` and start no workflow. Entries at or below the highest approved version are cleared; submitting a newer one clears the older ones.
