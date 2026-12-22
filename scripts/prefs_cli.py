#!/usr/bin/env python3
"""prefs_cli — see and change personal settings (config.json), shared by every skill.

Usage: prefs_cli.py show [--repo owner/repo]        every setting: value, source, choices
       prefs_cli.py set <key> <value> [--repo o/r]  check against the table, keep everything else
       prefs_cli.py unset <key> [--repo o/r]        back to the default
       prefs_cli.py resolve --skill pro-report      presentation values one skill applies
Without --repo, the repo layer is found from the current directory's origin remote.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SCRIPTS_ROOT = Path(__file__).resolve().parent
if str(_SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_ROOT))

from common.cli_parser import JSONArgumentParser, run_cli  # noqa: E402
from common.emit import emit  # noqa: E402
from common.preferences import detect_repo, resolve  # noqa: E402
from common.config import load_with_status  # noqa: E402
from common.settings_store import as_table, show_rows, write_value  # noqa: E402
from common.settings_table import all_settings, parse  # noqa: E402


def _split_repo(text):
    if not text:
        return None, None
    owner, _, repo = text.partition("/")
    return (owner, repo) if owner and repo else (None, "")


def cmd_show(args) -> int:
    owner, repo = _split_repo(args.repo)
    if repo == "":
        return emit({"ok": False, "code": "bad_repo", "error": "--repo must be owner/repo"})
    if not args.repo:
        owner, repo = detect_repo()
    data, status = load_with_status()
    rows = show_rows(all_settings(), data if isinstance(data, dict) else {}, owner, repo)
    changed = sum(row["source"] != "default" for row in rows)
    payload = {"ok": True, "code": "ok", "repo": f"{owner}/{repo}" if owner else None, "settings": rows,
               "table": as_table(rows), "summary": f"{len(rows)} settings, {changed} changed from the default",
               "next": "show `table` to the user; change one with prefs set <key> <value>"}
    if status == "unreadable":
        payload.update(code="config_unreadable", summary="config.json is not readable JSON, showing defaults",
                       next="fix the JSON syntax in ~/.projectops/config/config.json")
    return emit(payload)


def _write(args, raw) -> int:
    rows = {setting.key: setting for setting in all_settings()}
    setting = rows.get(args.key)
    if setting is None:
        return emit({"ok": False, "code": "unknown_key", "error": f"no setting named {args.key}",
                     "next": "prefs show lists every key"})
    owner, repo = _split_repo(args.repo)
    if repo == "":
        return emit({"ok": False, "code": "bad_repo", "error": "--repo must be owner/repo"})
    try:
        value = None if raw is None else parse(setting, raw)
        where = write_value(setting, value, owner, repo, is_removal=raw is None)
    except ValueError as error:
        return emit({"ok": False, "code": "invalid_value", "error": str(error)})
    verb = f"= {value}" if raw is not None else "back to the default"
    return emit({"ok": True, "code": "ok", "key": args.key, "value": value, "scope": where,
                 "summary": f"{args.key} {verb} ({where})"})


def cmd_set(args) -> int:
    return _write(args, args.value)


def cmd_unset(args) -> int:
    return _write(args, None)


def cmd_resolve(args) -> int:
    owner = repo = None
    if args.repo:
        if "/" not in args.repo:
            return emit({"ok": False, "code": "bad_repo", "error": "--repo must be owner/repo"})
        owner, repo = args.repo.split("/", 1)
    else:
        owner, repo = detect_repo()
    result = resolve(args.skill, owner, repo, load=True)
    keys = ", ".join(sorted(result["values"])) or "none (defaults)"
    payload = {**result, "repo": f"{owner}/{repo}" if owner else None,
               "summary": f"{args.skill} settings: {keys}"}
    if result.get("config_status") == "unreadable":
        # Silently falling back to defaults on a broken config hides why settings are ignored.
        # Defaults still work, so keep ok and report only through code.
        payload.update(code="config_unreadable",
                       summary=f"could not read config.json, using defaults ({args.skill})",
                       next="fix the JSON syntax in ~/.projectops/config/config.json")
    return emit(payload)


def build_parser() -> JSONArgumentParser:
    parser = JSONArgumentParser(prog="prefs_cli", description="Look up personal preferences")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("resolve", help="Final settings and their sources for one skill")
    p.add_argument("--skill", required=True)
    p.add_argument("--repo", default=None)
    p.set_defaults(func=cmd_resolve)
    p = sub.add_parser("show", help="Every setting with its value, source and choices")
    p.add_argument("--repo", default=None)
    p.set_defaults(func=cmd_show)
    for name, handler, help_text in (("set", cmd_set, "Change one setting"), ("unset", cmd_unset, "Back to the default")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("key")
        if name == "set":
            p.add_argument("value")
        p.add_argument("--repo", default=None, help="only this repository (owner/repo)")
        p.set_defaults(func=handler)
    return parser


if __name__ == "__main__":
    sys.exit(run_cli(build_parser()))
