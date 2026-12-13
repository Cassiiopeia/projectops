#!/usr/bin/env python3
"""linkedin_cli: pro-linkedin — manage the user's own LinkedIn profile and posts in a browser they signed in to.
Output is always JSON (ok, code, summary, next). Standard library only; extras installs only its own folder.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from linkedin_ops import audience, browser, commands, drafts, recipes, store  # noqa: E402
from linkedin_ops import writing_commands  # noqa: E402
from linkedin_ops.json_arguments import (BadArgumentsExit, JsonArgumentParser, bad_args_response,  # noqa: E402
                                         render_fields, split_output_options)

BRIEF_KEYS = ("ok", "code", "summary", "next", "error", "draft", "preview", "confirm_code", "ask_user")


def build_parser() -> JsonArgumentParser:
    parser = JsonArgumentParser(prog="linkedin_cli.py", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, handler, help_text: str):
        command = sub.add_parser(name, help=help_text)
        command.set_defaults(handler=handler)
        return command

    config = add("config", commands.config_command, "show or change settings (the agent does this, not the user)")
    config.add_argument("action", choices=["show", "set", "unset"])
    config.add_argument("--key")
    config.add_argument("--value")
    add("doctor", commands.doctor_command, "check pro-launch, settings and the terms notice")
    add("login", commands.login_command, "open the browser window for the user to sign in")
    add("status", commands.status_command, "is the window signed in")
    add("close", commands.close_command, "close the browser window")
    add("actions", commands.actions_command, "what can be done, and when it last worked here")
    add("show", commands.show_command, "steps and labels of one action").add_argument("action")
    prepare = add("prepare", commands.prepare_command, "store a draft and print what the user must approve")
    prepare.add_argument("action")
    prepare.add_argument("--input", required=True, help="JSON file of fields, or - for standard input")
    add("fill", commands.fill_command, "fill the form; saves and sends nothing").add_argument("draft")
    submit = add("submit", commands.submit_command, "press the final button once")
    submit.add_argument("draft")
    submit.add_argument("--confirm", required=True, help="confirm_code of the content the user approved")
    read = add("read", commands.read_command, "list own honors or certifications, or a post's comments")
    read.add_argument("what", choices=["honors", "certifications", "comments"])
    read.add_argument("--url", help="post address (comments)")
    add("drafts", commands.drafts_command, "list drafts")
    add("discard", commands.discard_command, "remove a draft").add_argument("draft")
    add("history", commands.history_command, "recent runs, what worked and notes")
    add("note", commands.note_command, "remember something about the site on this computer").add_argument("text")
    override = add("override", commands.override_command, "keep a working label or address on this computer")
    override.add_argument("action")
    override.add_argument("--step")
    override.add_argument("--names", help="labels separated by |")
    override.add_argument("--url")
    override.add_argument("--reset", action="store_true")
    feed = add("audience", audience.command, "how the user's network writes and what gets reactions (counts only)")
    feed.add_argument("action", choices=["run", "report"])
    feed.add_argument("--limit", type=int, default=100)
    for name, handler, actions, flags, help_text in (
            ("writing", writing_commands.setup, ["show", "set", "unset"], ["key", "value"],
             "choose sources, themes and disclosure rules"),
            ("topics", writing_commands.topics, ["list", "refresh", "add", "set"],
             ["sources", "title", "date", "category", "theme", "series", "status", "id"], "the backlog of things to post"),
            ("series", writing_commands.series, ["add", "calendar"], ["name", "ids"], "group topics and plan dates"),
            ("voice", writing_commands.voice, ["show", "set", "unset"], ["key", "value"], "the user's tone and rules")):
        command = add(name, handler, help_text)
        command.add_argument("action", choices=actions)
        for flag in flags:
            command.add_argument("--" + flag)
        if name == "topics":
            command.add_argument("--days", type=int)
            command.add_argument("--limit", type=int, default=20)
        if name == "series":
            command.add_argument("--weeks", type=int, default=4)
            command.add_argument("--per-week", type=int)
    checker = add("check", writing_commands.draft_check, "flag a draft that breaks the writing rules")
    checker.add_argument("--input", default="-")
    return parser


def run(argv: list) -> dict:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (drafts.DraftError, recipes.RecipeError, store.SettingError) as error:
        return {"ok": False, "code": "bad_input", "error": str(error)}
    except store.BusyError as error:
        return {"ok": False, "code": "busy", "error": str(error), "next": "wait for the other action to finish"}
    except browser.BrowserError as error:
        return {"ok": False, "code": error.code, "error": str(error), "next": error.next_step}
    except (OSError, json.JSONDecodeError) as error:
        return {"ok": False, "code": "bad_input", "error": str(error)}


def main(argv: list | None = None) -> int:
    argv, output_fields = split_output_options(sys.argv[1:] if argv is None else argv)
    is_brief = "--brief" in argv
    argv = [token for token in argv if token != "--brief"]
    try:
        payload = run(argv)
    except BadArgumentsExit as error:
        payload = bad_args_response(error)
    payload.setdefault("ok", True)
    payload.setdefault("code", "ok" if payload["ok"] else "error")
    payload["summary"] = payload.get("summary") or payload.get("error") or "done"
    payload.setdefault("next", None)
    if output_fields is not None and payload["ok"]:
        text, is_found = render_fields(payload, output_fields)
    else:
        if is_brief:
            payload = {key: value for key, value in payload.items() if key in BRIEF_KEYS}
        text, is_found = json.dumps(payload, ensure_ascii=False, default=str), True
    sys.stdout.write(text + "\n")
    return 0 if payload["ok"] and is_found else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stdin):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
