"""setup: the recommended first-time GitHub settings. Without --yes or --decline nothing is written"""
from __future__ import annotations

from common import config, first_use
from common.emit import emit
from pro_github import first_run
from pro_github.registry import Command


def run(args, api) -> int:
    language = first_run.language_of(args.lang)
    if args.decline:
        if not first_use.record(config.config_path(), first_run.SKILL_ID, first_use.DECLINED):
            return emit({"ok": False, "code": "config_unreadable", "error": "config.json could not be written"})
        return emit({"ok": True, "code": "declined", "summary": first_run.text(language, "declined")})
    if not args.yes:
        return emit({"ok": True, "code": "plan", "summary": "nothing is written without --yes",
                     "first_use": {**first_run.versions(),
                                   "no": first_use.command(first_run.SCRIPT, "setup", "--decline")},
                     "next": first_use.CARD_STEPS})
    try:
        result = first_run.apply(language)
    except ValueError as error:
        return emit({"ok": False, "code": "refused", "error": str(error)})
    except OSError:
        return emit({"ok": False, "code": "config_unreadable", "error": "config.json could not be written"})
    has_token = bool(config.get_github_pat())
    summary = first_run.text(language, "saved")
    payload = {"ok": True, "code": "saved" if has_token else "token_needed", **result}
    if not has_token:
        payload["token_command"] = first_run.token_command()
        payload["token_page"] = first_run.TOKEN_PAGE
        summary = f"{summary} {first_run.text(language, 'token_needed', page=first_run.TOKEN_PAGE)}"
        payload["next"] = ("show summary and token_command as written; the user runs the command in their own terminal "
                           "and never pastes the token into the chat. Then run the request again")
    payload["summary"] = summary
    return emit(payload)


def configure(parser) -> None:
    answer = parser.add_mutually_exclusive_group()
    answer.add_argument("--yes", action="store_true", help="save the recommended settings (existing values are kept)")
    answer.add_argument("--decline", action="store_true", help="save nothing and do not offer again")
    parser.add_argument("--lang", help="ko or en (default: preferences.language, then the locale)")


COMMANDS = [Command("setup", "first use: recommended settings, saved only with --yes", run, configure)]
