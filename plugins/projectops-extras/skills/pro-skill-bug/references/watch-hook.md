# The watch hook: the five rules

> When to read: you were started by an alarm and want to judge what it means, or the user asks what the hook watches or how to turn it off.

In Claude Code, the extras plugin's hook (`hooks/skill_bug_watch.py`) watches every projectops CLI and, on a suspected bug,
tells the main agent to start `pro-skill-bug` in a background subagent with a session id and an alarm number.

| Rule | Fires when |
|---|---|
| `workaround_after_failure` | a projectops command failed, then within 7 Bash calls (projectops calls count; the same command succeeding ends the wait) the same job was done by hand: launch → `adb`/`xcrun`/`idb`/`maestro`/`osascript`/CDP; github, changelog-deploy, report, oss-consult → `gh`, `curl api.github.com`, code calling `api.github.com`; commit → `git commit`; init-worktree → `git worktree add`; figma → `api.figma.com` |
| `missing_feature_reported` | the tool itself answered that it has no such feature (`not_supported`, `unsupported_*`, `unknown_subcommand` / `unknown_action` / `unknown_command` / `unknown_option`), once |
| `usage_error_repeated` | the same subcommand's argument error twice (an `invalid choice` here is kind `missing_feature`) |
| `same_failure_repeated` | same subcommand and code three times (`lock_held`, which says to wait and take the lock again, never counts; neither does `pr_exists`, nor a failing command wrapped in `orchestra lock run`) |
| `cli_crash` | a traceback inside a projectops file |

Using another tool from the start, with no projectops failure before it, is not a bug and never fires.
At most 3 per session. `skill-bug.auto_report`: `true` files without asking, `false` turns it off, unset asks the user before the first report.
