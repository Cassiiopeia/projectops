# Both stores: look, decide per store, speak up

For repos with a store release workflow. `store-state` answers `no store release workflow` elsewhere: then say nothing and go on as usual.

```bash
PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py changelog-deploy store-state --project-root {PROJECT_ROOT}
```

Read-only. Settings and release workflows are read from the fetched release branch (`settings_source` says which commit); if it cannot be read they come from the local folder and the summary says how far behind it is. Public listings need no key. Review states need the store keys in the environment (`ASC_KEY_ID`, `ASC_ISSUER_ID`, `ASC_KEY_PATH`; `GOOGLE_PLAY_SERVICE_ACCOUNT_JSON_BASE64`); without them say "unknown", never guess. Never print a key.

## At every deploy (before the release notes)

1. Tell each `news` line first.
2. Show one table, a row per store: public version, in review, rejected, submits to review on release, held and why.
3. Decide per store with `todo`. A store in its first review is left alone while the other one releases. When the two stores differ (one submits to review, the other stops before it), say so.
4. Ask the `todo` questions in the user's language. No answer, no change. An answer is recorded so it is not asked again: `store_deploy_config.py set <ios|android> deploy_mode ... --apply` and `set <ios|android> auto_submit_on_push true|false --apply` (`store-switches.md`). Lifting a hold (switching a workflow back on) also needs a yes; on a no, run `store-state --keep-held <ios|android>` once.

## After a submission: watch the review

Offer it once. Pick what the tool you run in can do:

| The tool can | Do |
|---|---|
| run a command in the background and wake you when it ends | run `store-state --wait 7200`; it returns when something changed or the time is up |
| schedule a later run | schedule `store-state`; speak only when `news` is not empty |
| neither | say that the next use of this skill or `store-state` will tell what changed |

Changes are measured against the last look (`~/.projectops/work/store-state/`). On approval or release say the version and the store. On rejection say which version, that the reason is in the store console, and the next step: fix, raise the version, release again.
