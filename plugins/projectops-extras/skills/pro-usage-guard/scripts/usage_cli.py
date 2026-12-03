#!/usr/bin/env python3
"""usage_cli: pro-usage-guard — usage limits per provider x profile and a go/stop/unknown answer from the owner's rules
Output is always JSON (ok, code, summary, next). Standard library only; extras installs only its own folder.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from usage_guard import commands, config, manage, waiting  # noqa: E402

# --brief keeps these keys, and these identifying keys inside list rows
BRIEF_KEYS = ("ok", "code", "summary", "next", "error", "hint", "warning", "verdict", "action", "free_at_local",
              "profile", "table_markdown")
BRIEF_ROW_KEYS = ("alias", "profile", "profile_alias", "provider", "status", "verdict", "index", "name", "text")


class _BadArgumentsExit(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class JsonArgumentParser(argparse.ArgumentParser):
    """Argument errors come back as JSON instead of stderr text"""

    def error(self, message):
        raise _BadArgumentsExit(message)


def emit(payload: dict, is_brief: bool = False) -> int:
    payload.setdefault("ok", True)
    payload.setdefault("code", "ok" if payload["ok"] else "error")
    payload.setdefault("summary", None)
    payload.setdefault("next", None)
    if is_brief:
        payload = _brief(payload)
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()
    return 0 if payload["ok"] else 1


def _brief(payload: dict) -> dict:
    kept = {key: value for key, value in payload.items() if key in BRIEF_KEYS}
    for key, value in payload.items():
        if isinstance(value, list) and value and all(isinstance(row, dict) for row in value):
            kept[key] = [{name: row[name] for name in BRIEF_ROW_KEYS if name in row} for row in value]
    return kept


def build_parser() -> argparse.ArgumentParser:
    parser = JsonArgumentParser(prog="usage_cli.py", description=__doc__)
    common = JsonArgumentParser(add_help=False)
    common.add_argument("--lang", help="ko or en for human text (default: config preferences.language, then OS locale)")
    common.add_argument("--brief", action="store_true", help="keep only summary keys")
    commands_parser = parser.add_subparsers(dest="command", required=True, parser_class=JsonArgumentParser)

    status = commands_parser.add_parser("status", parents=[common], help="usage table, provider x profile")
    status.add_argument("--profile", action="append", help="alias, default alias or path (repeatable)")
    status.add_argument("--provider", help="only this provider id")
    status.set_defaults(handler=commands.cmd_status)

    check = commands_parser.add_parser("check", parents=[common], help="go / stop / unknown for one profile")
    target = check.add_mutually_exclusive_group(required=True)
    target.add_argument("--profile", help="alias, default alias or path")
    target.add_argument("--agent", help="tool:name, e.g. paseo:claude-b")
    target.add_argument("--all", action="store_true", help="every profile with a usage source")
    check.add_argument("--model", help="the model the work will use (e.g. fable, gemini): its own window at 100%% also stops")
    check.add_argument("--at", help="evaluate rules at this ISO time instead of now (usage stays current)")
    check.set_defaults(handler=commands.cmd_check)

    wait = commands_parser.add_parser("wait", parents=[common], help="sleep until the profile is free, then answer once")
    wait_target = wait.add_mutually_exclusive_group(required=True)
    wait_target.add_argument("--profile", help="alias, default alias or path")
    wait_target.add_argument("--agent", help="tool:name, e.g. paseo:claude-b")
    wait.add_argument("--max", default=waiting.DEFAULT_WAIT_MAX, help="give up after this long (8h, 90m, 2h30m)")
    wait.add_argument("--model", help="as in check")
    wait.set_defaults(handler=waiting.cmd_wait, all=False)

    profiles_parser = commands_parser.add_parser("profiles", help="list, add, alias, remove profiles")
    profile_actions = profiles_parser.add_subparsers(dest="action", required=True, parser_class=JsonArgumentParser)
    profile_actions.add_parser("list", parents=[common]).set_defaults(handler=manage.cmd_profiles_list)
    add = profile_actions.add_parser("add", parents=[common], help="a folder or credential file the scan misses")
    add.add_argument("--provider", required=True)
    add.add_argument("--path", required=True)
    add.add_argument("--alias")
    add.set_defaults(handler=manage.cmd_profiles_add)
    alias = profile_actions.add_parser("alias", parents=[common], help="name a profile")
    alias.add_argument("--profile", required=True, help="current alias, default alias or path")
    alias.add_argument("--alias", required=True)
    alias.set_defaults(handler=manage.cmd_profiles_alias)
    remove = profile_actions.add_parser("remove", parents=[common], help="forget a saved alias")
    remove.add_argument("--alias", required=True)
    remove.set_defaults(handler=manage.cmd_profiles_remove)

    rules_parser = commands_parser.add_parser("rules", help="list, add, remove rules; options")
    rule_actions = rules_parser.add_subparsers(dest="action", required=True, parser_class=JsonArgumentParser)
    rule_actions.add_parser("list", parents=[common]).set_defaults(handler=manage.cmd_rules_list)
    rule_add = rule_actions.add_parser("add", parents=[common], help="cap a window for a target")
    rule_add.add_argument("--target", required=True, help="alias, provider:<id> or *")
    rule_add.add_argument("--window", required=True, help="five_hour, seven_day, weekly:<model>, or a provider window")
    rule_add.add_argument("--cap", type=float, help="percent (a cap rule)")
    rule_add.add_argument("--pace", action="store_true", help="pace rule: stop when used runs ahead of elapsed time")
    rule_add.add_argument("--margin", type=float, help="pace rule: allowed lead in percent points (default 10)")
    rule_add.add_argument("--days", help="mon-fri, weekdays, weekend, mon,wed (default every day)")
    rule_add.add_argument("--from", dest="from_time", help="HH:MM (with --to)")
    rule_add.add_argument("--to", dest="to_time", help="HH:MM; earlier than --from = past midnight")
    rule_add.set_defaults(handler=manage.cmd_rules_add)
    rule_remove = rule_actions.add_parser("remove", parents=[common])
    rule_remove.add_argument("--index", required=True, type=int)
    rule_remove.set_defaults(handler=manage.cmd_rules_remove)
    options = rule_actions.add_parser("options", parents=[common], help="on_unknown, reset_soon_minutes, timezone")
    options.add_argument("--on-unknown", choices=config.ON_UNKNOWN_CHOICES, help="login expired or missing (default stop)")
    options.add_argument("--on-lookup-error", choices=config.ON_UNKNOWN_CHOICES,
                         help="usage endpoint 429 / 5xx / network with no earlier reading (default go)")
    options.add_argument("--reset-soon-minutes", type=int)
    options.add_argument("--timezone", help="IANA name, e.g. Asia/Seoul")
    options.add_argument("--enforce-hook", choices=("on", "off"),
                         help="PreToolUse hook denies Agent / Paseo dispatch on stop (Claude Code, projectops-extras plugin)")
    options.add_argument("--ask-on-orchestration", choices=("on", "off"),
                         help="ask once per conversation before orchestration whether to apply the rules")
    options.set_defaults(handler=manage.cmd_rules_options)

    agent_parser = commands_parser.add_parser("agent-map", help="Paseo / Orca provider name > profile alias")
    agent_actions = agent_parser.add_subparsers(dest="action", required=True, parser_class=JsonArgumentParser)
    agent_actions.add_parser("list", parents=[common]).set_defaults(handler=manage.cmd_agent_map_list)
    agent_set = agent_actions.add_parser("set", parents=[common])
    agent_set.add_argument("--tool", required=True, help="paseo or orca")
    agent_set.add_argument("--name", required=True, help="the tool's provider name, e.g. claude-b")
    agent_set.add_argument("--alias", required=True)
    agent_set.set_defaults(handler=manage.cmd_agent_map_set)
    return parser


def main(argv: list[str]) -> int:
    try:
        args = build_parser().parse_args(argv)
    except _BadArgumentsExit as error:
        return emit({"ok": False, "code": "bad_args", "summary": error.message,
                     "next": "usage_cli.py <status|check|wait|profiles|rules|agent-map> --help"})
    try:
        return emit(args.handler(args), getattr(args, "brief", False))
    except config.ConfigError as error:
        return emit({"ok": False, "code": "config_unreadable", "summary": str(error),
                     "next": "fix ~/.projectops/config/config.json by hand; it is never overwritten while unreadable"})
    except ValueError as error:
        return emit({"ok": False, "code": "bad_args", "summary": str(error)[:200]})


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
