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

from usage_guard import commands, config, first_run, manage, omp_hook, pick, waiting  # noqa: E402
from usage_guard.json_arguments import (BadArgumentsExit, JsonArgumentParser, bad_args_response, write_line, render_fields,  # noqa: E402
                                        split_output_options)

# --brief keeps these keys, and these identifying keys inside list rows
BRIEF_KEYS = ("ok", "code", "summary", "next", "error", "hint", "warning", "verdict", "action", "free_at_local",
              "profile", "selected", "selected_agents", "table_markdown", "first_use")
BRIEF_ROW_KEYS = ("alias", "profile", "profile_alias", "provider", "status", "verdict", "index", "name", "text")


# --field / --fields of this run (set by main, read by emit)
_output_fields = None
# check --exit-code: the profile may not take work now (stop, or unknown handled as stop)
EXIT_NOT_GO = 3


def emit(payload: dict, is_brief: bool = False) -> int:
    payload.setdefault("ok", True)
    payload.setdefault("code", "ok" if payload["ok"] else "error")
    payload.setdefault("summary", None)
    payload.setdefault("next", None)
    if _output_fields is not None and payload["ok"]:
        text, is_found = render_fields(payload, _output_fields)
        write_line(text)
        return 0 if is_found else 1
    if is_brief:
        payload = _brief(payload)
    write_line(json.dumps(payload, ensure_ascii=False, default=str))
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
    check.add_argument("--exit-code", action="store_true",
                       help="exit 0 only when the answer is go, 3 on stop or unknown (for a scheduler precheck)")
    check.set_defaults(handler=commands.cmd_check)

    pick_cmd = commands_parser.add_parser("pick", parents=[common], help="pick best allowed profile for a model")
    pick_cmd.add_argument("--model", help="model name (optional; omitted skips model_rules and picks by headroom)")
    pick_cmd.add_argument("--profiles", action="append", help="comma-separated or repeated profile aliases to consider")
    pick_cmd.add_argument("--provider", help="limit candidates to this provider id")
    pick_cmd.add_argument("--at", help="evaluate rules at this ISO time instead of now (usage stays current)")
    pick_cmd.set_defaults(handler=pick.cmd_pick)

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
    current = profile_actions.add_parser("current", parents=[common], help="which profile a config folder is")
    current.add_argument("--provider", required=True)
    current.add_argument("--folder", required=True)
    current.set_defaults(handler=manage.cmd_profiles_current)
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
    rule_add.add_argument("--cap", type=float, help="percent (a cap rule); seven_day defaults to 90")
    rule_add.add_argument("--exempt-on-reset-day", action="store_true",
                          help="ignore this rule on the local calendar day its window resets")
    rule_add.add_argument("--pace", action="store_true", help="pace rule: stop when used runs ahead of elapsed time")
    rule_add.add_argument("--margin", type=float, help="pace rule: allowed lead in percent points (default 10)")
    rule_add.add_argument("--days", help="mon-fri, weekdays, weekend, mon,wed (default every day)")
    rule_add.add_argument("--from", dest="from_time", help="HH:MM (with --to)")
    rule_add.add_argument("--to", dest="to_time", help="HH:MM; earlier than --from = past midnight")
    rule_add.add_argument("--until", help="YYYY-MM-DD: last local day the rule applies (default no end)")
    rule_add.add_argument("--until-reset", action="store_true",
                          help="the rule ends at the window's next reset (--target is one profile)")
    rule_add.add_argument("--keep-near-reset", action="store_true",
                          help="keep the rule in the reset-soon minutes too (an account shared with someone else)")
    rule_add.set_defaults(handler=manage.cmd_rules_add)
    rule_remove = rule_actions.add_parser("remove", parents=[common])
    rule_remove.add_argument("--index", required=True, type=int)
    rule_remove.set_defaults(handler=manage.cmd_rules_remove)
    options = rule_actions.add_parser("options", parents=[common], help="on_unknown, reset_soon_minutes, timezone")
    options.add_argument("--on-unknown", choices=config.ON_UNKNOWN_CHOICES, help="login expired or missing (default stop)")
    options.add_argument("--on-lookup-error", choices=config.ON_UNKNOWN_CHOICES,
                         help="usage endpoint 429 / 5xx / network with no earlier reading, or a hook check that did not answer (default go)")
    options.add_argument("--check-timeout-seconds", type=int,
                         help="how long the hooks wait for a check (default 10, max 15)")
    options.add_argument("--reset-soon-minutes", type=int)
    options.add_argument("--reset-soon-minutes-for", action="append", metavar="WINDOW=MINUTES",
                         help="per-window reset-soon override, e.g. seven_day=1440; WINDOW=default removes it (repeatable)")
    options.add_argument("--timezone", help="IANA name, e.g. Asia/Seoul")
    options.add_argument("--enforce-hook", choices=("on", "off"),
                         help="PreToolUse hook denies Agent / Paseo dispatch on stop (Claude Code, projectops-extras plugin)")
    options.add_argument("--ask-on-orchestration", choices=("on", "off"),
                         help="ask once per conversation before orchestration whether to apply the rules")
    options.add_argument("--enforce-prompt-hook", choices=("on", "off"),
                         help="UserPromptSubmit / omp prompt hook blocks new prompts on stop (off by default)")
    options.add_argument("--handoff-prefix",
                         help="prompt prefix allowing one wrap-up turn when blocked only by usage cap (default [handoff])")
    options.set_defaults(handler=manage.cmd_rules_options)

    model_parser = commands_parser.add_parser("model-rules", help="list, add, remove model-to-profile policy rules")
    model_actions = model_parser.add_subparsers(dest="action", required=True, parser_class=JsonArgumentParser)
    model_actions.add_parser("list", parents=[common]).set_defaults(handler=manage.cmd_model_rules_list)
    model_add = model_actions.add_parser("add", parents=[common], help="add an only, deny or prefer model rule")
    model_add.add_argument("--action", dest="rule_action", required=True, choices=("only", "deny", "prefer"))
    model_add.add_argument("--model", required=True, help="model pattern (e.g. opus*, sonnet5.5, haiku)")
    model_add.add_argument("--profiles", required=True, help="comma-separated profile aliases (ordered for prefer)")
    model_add.add_argument("--days", help="mon-fri, weekdays, weekend, mon,wed (default every day)")
    model_add.add_argument("--from", dest="from_time", help="HH:MM (with --to)")
    model_add.add_argument("--to", dest="to_time", help="HH:MM; earlier than --from = past midnight")
    model_add.set_defaults(handler=manage.cmd_model_rules_add)
    model_remove = model_actions.add_parser("remove", parents=[common])
    model_remove.add_argument("--index", required=True, type=int)
    model_remove.set_defaults(handler=manage.cmd_model_rules_remove)

    agent_parser = commands_parser.add_parser("agent-map", help="Paseo / Orca provider name > profile alias")
    agent_actions = agent_parser.add_subparsers(dest="action", required=True, parser_class=JsonArgumentParser)
    agent_actions.add_parser("list", parents=[common]).set_defaults(handler=manage.cmd_agent_map_list)
    agent_set = agent_actions.add_parser("set", parents=[common])
    agent_set.add_argument("--tool", required=True, help="paseo or orca")
    agent_set.add_argument("--name", required=True, help="the tool's provider name, e.g. claude-b")
    agent_set.add_argument("--alias", required=True)
    agent_set.set_defaults(handler=manage.cmd_agent_map_set)
    omp_parser = commands_parser.add_parser("omp-hook", help="install, check, or remove the omp guard extension")
    omp_actions = omp_parser.add_subparsers(dest="action", required=True, parser_class=JsonArgumentParser)
    for action_name, handler in (("status", omp_hook.cmd_omp_hook_status),
                                 ("install", omp_hook.cmd_omp_hook_install),
                                 ("remove", omp_hook.cmd_omp_hook_remove)):
        sub = omp_actions.add_parser(action_name, parents=[common])
        sub.add_argument("--config-dir", help="omp agent config dir (default: $PI_CODING_AGENT_DIR or ~/.omp/agent)")
        if action_name == "install":
            sub.add_argument("--profile", help="pin this omp profile to a usage-guard profile alias")
        sub.set_defaults(handler=handler)

    setup = commands_parser.add_parser("setup", parents=[common], help="first use: recommend usage limit rules")
    answer = setup.add_mutually_exclusive_group()
    answer.add_argument("--yes", action="store_true", help="save the recommended rules")
    answer.add_argument("--decline", action="store_true", help="save nothing and do not offer again")
    setup.add_argument("--cap", type=float, help="percent instead of the recommended one")
    setup.set_defaults(handler=first_run.cmd_setup)

    return parser


def main(argv: list[str]) -> int:
    global _output_fields
    argv, _output_fields = split_output_options(list(sys.argv[1:] if argv is None else argv))
    try:
        args = build_parser().parse_args(argv)
    except BadArgumentsExit as error:
        return emit(bad_args_response(error))
    try:
        payload = args.handler(args)
        # A field lookup prints only that field: a card there would be counted as shown and never seen
        if args.handler is commands.cmd_status and _output_fields is None:
            first_run.attach(payload, args)
        code = emit(payload, getattr(args, "brief", False))
        if code == 0 and getattr(args, "exit_code", False) and payload.get("action") != "go":
            return EXIT_NOT_GO
        return code
    except config.ConfigError as error:
        return emit({"ok": False, "code": "config_unreadable", "summary": str(error),
                     "next": "fix ~/.projectops/config/config.json by hand; it is never overwritten while unreadable"})
    except ValueError as error:
        return emit({"ok": False, "code": "bad_args", "summary": str(error)[:200]})


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
