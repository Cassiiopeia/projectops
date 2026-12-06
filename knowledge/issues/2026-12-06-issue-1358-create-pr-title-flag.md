---
type: issue-knowledge
id: "issue-1358"
title: "create-pr takes --title by rewriting argv, because optional positionals break Python 3.9"
created: 2026-12-06
topics: ["pro-github", "cli", "python39"]
status: active
related: []
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1358"
{"ok": false, "code": "bad_args", "summary": "unrecognized arguments: --field frontmatter", "next": "brain_cli.py status | collect | setup | connect | install | write | doctor | gaps [options]"}
pr: 1367
pr_url: "https://github.com/Cassiiopeia/projectops/pull/1367"
deploy_version: "4.131.0"
---

# create-pr takes --title by rewriting argv, because optional positionals break Python 3.9

`github create-pr` accepts `--title` and a wrong argument shows that subcommand's usage.

## Decision
- `--title T` is moved into the title slot before parsing (`move_title_option_to_positional()` via `Command.rewrite_argv`);
  `title` stays a required positional.
- Rejected: `title` as `nargs="?"` plus `--title`. On Python 3.9 argparse fills every optional positional with nothing at
  the first positional chunk, so `create-pr o r --head h --base b T body.md` failed. 3.12+ hides this, so test on 3.9.

## Code pointers
- `skills/pro-github/scripts/pro_github/commands/pulls.py > move_title_option_to_positional()`
- `skills/pro-github/scripts/pro_github/cli.py > _SubcommandUsageParser`

## Cautions
- Do not make `create-pr` positionals optional again.
- Other CLIs on `scripts/common/cli_parser.py` still show top-level usage for unknown arguments after a subcommand.

## Verification
Same parse results for eight call shapes on Python 3.14 and 3.9.6; watch tests and rule ledger pass.
