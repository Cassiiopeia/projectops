# Store release switches: what an automatic release will do

Applies to repos with Play Store or TestFlight deploy workflows. The switches live in `.github/config/store-deploy.json`; the commands run in the repo that has the file (`python3 .github/scripts/store_deploy_config.py ...`).

## Before every deploy

Run `show` and say one line: "This release will go up to TestFlight only", or "will be submitted for App Store review and released on approval". Run `check` when the owner changed a workflow or says a setting is ignored: it exits 1 and names the workflow input whose default would override the file.

| Owner says | Command |
|---|---|
| "what will the next release do" | `show` (add `--variable IOS_DEPLOY_MODE=<value>` for a repo variable you know) |
| "is my submit setting really used" | `check` |
| "submit to review on every release" | `set ios deploy_mode store_submit` and `set ios auto_submit_on_push true` |
| "iOS only up to TestFlight" | `set ios deploy_mode store_only` |
| "use a fixed store message" | `set store whats_new.fixed true` (text empty = `Improved features and fixed bugs.`; `set store whats_new.text "<text>"` for another one) |
| "Android only up to closed testing" | `set android track closed` (`internal` = internal testing only, `open` = internal, closed and open testing; each keeps production off) |
| "release both stores to review" | `set ios deploy_mode store_submit`, `set android deploy_mode store_submit`, and `auto_submit_on_push true` on each |
| "roll production out to 10% first" | `set android production_rollout 10%` (`0.1` and `full` work too; a person raises the share in Play Console) |
| "I release Android by hand after approval" | `set android release_after_approval "by hand"` (`manual`; `auto` goes live when approved). Changes only `store_submit`. iOS keeps the repo variable `STORE_RELEASE_MODE` |
| "always submit for review, in all my repos" | `set --personal ios deploy_mode store_submit` and `set --personal ios auto_submit_on_push true` (the personal default) |
| "only this time, stop at TestFlight" / "internal testing only this time" | change nothing: run the workflow manually and pick `store_only` (Android: also `promote_to_closed_testing` `false`); the saved file stays |

`set` prints the change and writes only with `--apply`; show the change, get the owner's yes, then run it again with `--apply`. An invalid value or combination is refused with the reason (`track production`: production is chosen with `deploy_mode`).

## Set once: personal default

The owner's lasting choice for every repo lives in the projectops user config (`github.changelog_deploy.store_defaults`, same shape as `store-deploy.json`). Precedence: a repo's own `store-deploy.json` always wins; the personal default is only for a repo with no store setting at all, and a deploy never reads it until it is recorded in the repo.

- `show` in such a repo ends with a "Personal default ... (from personal default)" block. Run `adopt --apply` without asking again (the owner chose it once), say one line ("Applied your personal store default: iOS submits for review on every release"), and commit `.github/config/store-deploy.json` with the release.
- `set` in such a repo writes only what it names and lists the personal keys it leaves out. To keep them, run `adopt --apply` first, then `set` (`adopt` records nothing once the repo has its own setting). `--no-personal` hides the list.
- A lasting choice stated in conversation ("always ...") goes through `set` (this repo) or `set --personal` (all repos), never only into the session. "This time only" changes nothing.

## Rules to keep

- A workflow choice input defaults to `default` (no choice). A real default such as `store_only` beats the file whenever a release wakes the workflow with no inputs.
- An automatic release goes past TestFlight or internal testing only with `auto_submit_on_push: true`; otherwise `store_prepare` and `store_submit` drop to `store_only`.
- The fixed store text pins only the store field; TestFlight and tester notes stay the detailed changelog.
