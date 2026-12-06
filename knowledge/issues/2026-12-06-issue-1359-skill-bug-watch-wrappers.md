---
type: issue-knowledge
id: "issue-1359"
title: "skill-bug watch reads shell-function wrappers and limits launch workarounds to device subcommands"
created: 2026-12-06
topics: ["pro-skill-bug", "hooks", "launch"]
status: active
related: []
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1359"
{"ok": false, "code": "bad_args", "summary": "unrecognized arguments: --field frontmatter", "next": "brain_cli.py status | collect | setup | connect | install | write | doctor | gaps [options]"}
pr: 1368
pr_url: "https://github.com/Cassiiopeia/projectops/pull/1368"
deploy_version: "4.131.1"
---

# skill-bug watch reads shell-function wrappers and limits launch workarounds to device subcommands

## Background
A `launch learn` failure, a successful retry through `L(){ ... launch "$@"; }; L learn`, then an unrelated `xcrun` raised
`workaround_after_failure`. The wrapper call had no readable subcommand, so the retry did not clear the pending failure.

## Decision
- `_expand_cli_function_wrappers()` drops the wrapper definition and replaces each call with the wrapped CLI call.
- `WORKAROUND_SUBCOMMANDS_BY_SKILL`: for launch only `detect, devices, device, app, web, desktop` failures wait for a
  raw-tool workaround. A raw tool can replace a tap or a capture, not `learn`/`recall`/`cred`.

## Code pointers
- `plugins/projectops-extras/hooks/skill_bug_rules.py > _expand_cli_function_wrappers(), _can_raw_tool_replace()`

## Cautions
- A new launch subcommand that drives devices must be added to the list, or its failures never pair with a workaround.
- Only the first CLI call in one Bash command is classified.

## Verification
The issue's sequence replayed through `classify_call()`/`evaluate()` before and after on Python 3.14 and 3.9: false alarms
gone, real workarounds (`app shot` > `xcrun screenshot`, wrapper `app tap` > `adb`) still alarm.
