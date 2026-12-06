---
type: issue-knowledge
id: "issue-1370"
title: "Every CLI answers a wrong argument with the rejecting subcommand's usage; standalone CLIs get --field"
created: 2026-12-06
topics: ["skills", "cli", "argparse", "sync-extras"]
status: active
related: ["[[issue-1358]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1370"
capture_mode: "issue-end"
captured_at: "2026-12-06T17:20:35+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.131.1"
build_number: 668
issue: 1370
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1370"
commit_base: "80acb3300643b5ace6c7dd0b9ffbf28279c40748"
commit_head: "58c544f4ecebfcf367b9f83f6cec96dcc8eed18d"
commit_count: 1
changed_modules: ["plugins", "scripts", "skills"]
main_files: ["scripts/common/json_arguments.py", "scripts/common/cli_parser.py", "scripts/sync_extras.py", "skills/pro-github/scripts/pro_github/cli.py"]
lines_added: 973
lines_deleted: 112
---

# Every CLI answers a wrong argument with the rejecting subcommand's usage; standalone CLIs get --field

## Decision
- One argument parser original, `scripts/common/json_arguments.py`: argparse errors raise `BadArgumentsExit(message, parser)`,
  and `bad_args_response` builds one `bad_args` answer with that parser's usage and `--help` hint.
- Subcommand parsers reject their own leftovers (override of `parse_known_args` on parsers made by `add_subparsers`).
- Standalone CLIs (orchestra, brain, usage-guard, gbrain, skill-bug, arch) use generated copies and accept `--field` / `--fields`
  with the core rules (one path prints the raw value, missing path answers `field_not_found`).

## Why
- argparse reports unknown arguments from the top-level parser, so agents got the whole subcommand list instead of the
  usage they needed, then guessed and worked around skills.
- The six standalone CLIs had drifted hand copies of the parser and no `--field`, unlike the core CLIs.

## Cautions
- Edit only the original, then run `python3 scripts/sync_extras.py`; the copies are generated.
- `--field` / `--fields` are removed from argv before parsing and only shape successful answers.
- orchestra exits 0 even on `field_not_found` (its JSON carries the code); the others exit 1.
- Probe on Python 3.9 too: optional positionals behave differently before 3.12.

## Verified
Python 3.9.6 and 3.14.1 probes of all six standalone CLIs and core github/commit CLIs (wrong option, `--field`, `--fields`,
missing path). Watch tests pass.
