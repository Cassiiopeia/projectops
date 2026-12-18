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
| "only this time, stop at TestFlight" | change nothing: run the workflow manually and pick `store_only`; the saved file stays |

`set` prints the change and writes only with `--apply`; show the change, get the owner's yes, then run it again with `--apply`. An invalid value or combination is refused with the reason.

## Rules to keep

- A workflow choice input defaults to `default` (no choice). A real default such as `store_only` beats the file whenever a release wakes the workflow with no inputs.
- An automatic release goes past TestFlight or internal testing only with `auto_submit_on_push: true`; otherwise `store_prepare` and `store_submit` drop to `store_only`.
- The fixed store text pins only the store field; TestFlight and tester notes stay the detailed changelog.
