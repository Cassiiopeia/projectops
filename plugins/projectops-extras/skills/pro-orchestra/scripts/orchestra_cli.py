#!/usr/bin/env python3
"""orchestra_cli: pro-orchestra — run state (ledger of tasks, roster of agents) for one lead agent and its workers
Output is always JSON (ok, code, summary, next) and the exit code is 0 whenever JSON was printed. Standard library only
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from orchestra import (config, decision_commands, dispatch_commands, lead_state, ledger_commands,  # noqa: E402
                       message_commands, metrics_commands, project, reap_commands, roster_commands, router_commands, store,
                       strings, succession_commands)
from orchestra.defaults import LEAD_ROLE_NAME  # noqa: E402

# --brief keeps these keys, and these identifying keys inside list rows
BRIEF_KEYS = ("ok", "code", "summary", "next", "error", "hint", "warning", "warnings", "project", "run_id", "lead_role", "lead",
              "task_counts", "table_markdown", "task_id", "status", "action", "role", "agent", "mode", "route_reason",
              "profile", "model", "gates", "can_dispatch", "runtime", "agent_id", "call", "brief_path", "decision_id",
              "kind", "sender", "receiver", "receiver_agent_id", "messages_since_status_change", "reason", "trigger",
              "successor", "successor_agent_name", "message", "wait_command", "handoff_path", "handoff", "old_lead_message",
              "is_downgrade", "phase", "counts", "compare_run_id")
BRIEF_ROW_KEYS = ("id", "title", "kind", "status", "owner_role", "role", "agent_id", "session_id", "runtime", "profile",
                  "key", "value", "source", "time", "reason", "task_id", "question", "action", "task_ids", "status_call", "call",
                  "parent", "to_parent", "resume", "retry_action", "count")
# Task statuses in lifecycle order for the counts line; statuses not listed follow in alphabetical order
STATUS_DISPLAY_ORDER = ("todo", "claimed", "running", "reported", "verified", "failed", "interrupted", "cancelled")
# Longest cell text in the markdown table
TABLE_CELL_MAX_CHARACTERS = 60


class _BadArgumentsExit(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class JsonArgumentParser(argparse.ArgumentParser):
    """Argument errors come back as JSON instead of stderr text"""

    def error(self, message):
        raise _BadArgumentsExit(message)


def emit(payload: dict, is_brief: bool = False) -> int:
    """Print the JSON answer. Exit 0 for ok and not ok alike: the verdict is in `ok`, so no harness drops stdout"""
    payload.setdefault("ok", True)
    payload.setdefault("code", "ok" if payload["ok"] else "error")
    payload.setdefault("summary", None)
    payload.setdefault("next", None)
    if is_brief:
        payload = _brief(payload)
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()
    return 0


def _brief(payload: dict) -> dict:
    kept = {key: value for key, value in payload.items() if key in BRIEF_KEYS}
    for key, value in payload.items():
        if isinstance(value, list) and value and all(isinstance(row, dict) for row in value):
            kept[key] = [{name: row[name] for name in BRIEF_ROW_KEYS if name in row} for row in value]
    return kept


def _use_utf8_output() -> None:
    """Korean text must print on a Windows console whose code page is not UTF-8 (cp949)"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError, ValueError):
            continue


# init

def cmd_init(args) -> dict:
    """New run folder in this project > it becomes the current run"""
    texts = strings.Strings(strings.language(args.lang))
    project_info = project.detect(Path.cwd())
    run_id = store.create_run(project_info.key, args.goal)
    store.set_current(project_info.key, run_id)
    summary = texts.text("init.started", run_id=run_id, project=project_info.key)
    if args.goal:
        summary += "\n" + texts.text("init.goal", goal=args.goal)
    return {"ok": True, "code": "ok", "project": project_info.key, "run_id": run_id, "lead_role": LEAD_ROLE_NAME,
            "goal": args.goal, "summary": summary, "next": "orchestra_cli.py status"}


# status

def cmd_status(args) -> dict:
    """Current run: lead first (any session can find it), then task counts, then a short table of roles and tasks"""
    texts = strings.Strings(strings.language(args.lang))
    project_info = project.detect(Path.cwd())
    run_id = store.current_run_id(project_info.key)
    if run_id is None:
        return {"ok": False, "code": "no_current_run", "project": project_info.key,
                "summary": texts.text("status.no_run", project=project_info.key),
                "next": 'orchestra_cli.py init --goal "<what this run should achieve>"'}
    run = store.run_dir(project_info.key, run_id)
    run_meta = store.read_json(run / store.RUN_FILE_NAME, {})
    # run.json never changes after init; ledger and roster change under their locks, so they are read under them too
    ledger = store.read_json_locked(run / store.LEDGER_FILE_NAME, store.new_ledger())
    roster = store.read_json_locked(run / store.ROSTER_FILE_NAME, store.new_roster())

    saved_tasks = ledger.get("tasks") if isinstance(ledger.get("tasks"), list) else []
    saved_roles = roster.get("roles") if isinstance(roster.get("roles"), dict) else {}
    task_rows = [_task_row(task) for task in saved_tasks if isinstance(task, dict)]
    role_rows = [_role_row(name, entry) for name, entry in saved_roles.items() if isinstance(entry, dict)]
    task_counts = _count_by_status(task_rows)
    lead_row = next((row for row in role_rows if row["role"] == LEAD_ROLE_NAME), None)
    handover = lead_state.read_state(run)
    summary_lines = [_lead_line(texts, lead_row), *_handover_lines(texts, handover), _task_counts_line(texts, task_counts)]
    return {"ok": True, "code": "ok", "project": project_info.key, "run_id": run_id, "goal": run_meta.get("goal"),
            "lead": lead_row, "succession": handover, "task_counts": task_counts, "roles": role_rows, "tasks": task_rows,
            "table_markdown": _table_markdown(role_rows, task_rows),
            "summary": "\n".join(summary_lines), "next": None}


def _task_row(task: dict) -> dict:
    return {"id": task.get("id"), "title": task.get("title"), "kind": task.get("kind"),
            "status": task.get("status"), "owner_role": task.get("owner_role")}


def _role_row(role: str, entry: dict) -> dict:
    return {"role": role, "agent_id": entry.get("agent_id"), "session_id": entry.get("session_id"),
            "runtime": entry.get("runtime"), "profile": entry.get("profile")}


def _count_by_status(task_rows: list) -> dict:
    counts: dict = {}
    for row in task_rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    ordered = sorted(counts, key=lambda status: (_status_rank(status), str(status)))
    return {status: counts[status] for status in ordered}


def _status_rank(status) -> int:
    return STATUS_DISPLAY_ORDER.index(status) if status in STATUS_DISPLAY_ORDER else len(STATUS_DISPLAY_ORDER)


def _lead_line(texts: strings.Strings, lead_row) -> str:
    if lead_row is None:
        return texts.text("status.no_lead")
    session = lead_row["session_id"] or lead_row["agent_id"] or "?"
    return texts.text("status.lead", session=session, profile=lead_row["profile"] or "?")


def _handover_lines(texts: strings.Strings, handover) -> list:
    """One line while the lead is at a save point or waits for its successor; nothing otherwise"""
    if not handover:
        return []
    if handover["state"] == lead_state.STATE_SAVE_POINT:
        return [texts.text("status.save_point", since=handover.get("since"))]
    return [texts.text("status.awaiting_lead", since=handover.get("since"),
                       successor=handover.get("successor") or texts.text("succession.same_account"))]


def _task_counts_line(texts: strings.Strings, task_counts: dict) -> str:
    if not task_counts:
        return texts.text("status.no_tasks")
    items = [texts.text("status.count_item", count=count, status=status) for status, count in task_counts.items()]
    return texts.text("status.tasks", counts=", ".join(items))


def _table_markdown(role_rows: list, task_rows: list) -> str:
    sections = []
    if role_rows:
        sections.append(_markdown_table(
            ("role", "agent", "runtime", "profile"),
            [(row["role"], row["session_id"] or row["agent_id"], row["runtime"], row["profile"]) for row in role_rows]))
    if task_rows:
        sections.append(_markdown_table(
            ("task", "kind", "status", "owner", "title"),
            [(row["id"], row["kind"], row["status"], row["owner_role"], row["title"]) for row in task_rows]))
    return "\n\n".join(sections)


def _markdown_table(headers: tuple, rows: list) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(_table_cell(cell) for cell in row) + " |" for row in rows]
    return "\n".join(lines)


def _table_cell(cell_value) -> str:
    """One markdown cell: pipes and line breaks would split it, long text is cut"""
    text = "" if cell_value is None else str(cell_value)
    text = text.replace("|", "/").replace("\r", " ").replace("\n", " ")
    return text if len(text) <= TABLE_CELL_MAX_CHARACTERS else text[:TABLE_CELL_MAX_CHARACTERS - 3] + "..."


# effective

def cmd_effective(args) -> dict:
    """Every setting of this project with its value and the layer it comes from (default, user, project, personal)"""
    texts = strings.Strings(strings.language(args.lang))
    project_info = project.detect(Path.cwd())
    effective = config.load(project_info)
    key_rows = [{"key": key, "value": value, "source": source} for key, value, source in effective.leaf_rows()]
    payload = {"ok": True, "code": "ok", "project": project_info.key, "keys": key_rows,
               "table_markdown": _effective_table(key_rows),
               "summary": _effective_summary(texts, project_info.key, key_rows), "next": None}
    if effective.project_alias_keys:
        payload["warning"] = texts.text("effective.alias_in_project", keys=", ".join(effective.project_alias_keys))
    return payload


def _effective_table(key_rows: list) -> str:
    return _markdown_table(("key", "value", "source"),
                           [(row["key"], json.dumps(row["value"], ensure_ascii=False), row["source"]) for row in key_rows])


def _effective_summary(texts: strings.Strings, project_key: str, key_rows: list) -> str:
    counts_by_source = {row["source"]: 0 for row in key_rows}
    for row in key_rows:
        counts_by_source[row["source"]] += 1
    counts = [texts.text("effective.count_item", count=counts_by_source[source], source=source)
              for source in config.LAYER_ORDER if source in counts_by_source]
    return texts.text("effective.summary", project=project_key, count=len(key_rows), counts=", ".join(counts))


# parser

def build_parser() -> argparse.ArgumentParser:
    parser = JsonArgumentParser(prog="orchestra_cli.py", description=__doc__)
    common = JsonArgumentParser(add_help=False)
    common.add_argument("--lang", help="ko or en for human text (default: config preferences.language, then OS locale)")
    common.add_argument("--brief", action="store_true", help="keep only summary keys")
    commands_parser = parser.add_subparsers(dest="command", required=True, parser_class=JsonArgumentParser)

    init = commands_parser.add_parser("init", parents=[common], help="start a run in this project (current run)")
    init.add_argument("--goal", help="what this run should achieve (kept in run.json)")
    init.set_defaults(handler=cmd_init)

    status = commands_parser.add_parser("status", parents=[common], help="current lead, task counts, roles and tasks")
    status.set_defaults(handler=cmd_status)

    effective = commands_parser.add_parser("effective", parents=[common],
                                           help="every setting of this project with its value and source layer")
    effective.set_defaults(handler=cmd_effective)

    ledger_commands.register(commands_parser, common)
    roster_commands.register(commands_parser, common)
    router_commands.register(commands_parser, common)
    dispatch_commands.register(commands_parser, common)
    message_commands.register(commands_parser, common)
    decision_commands.register(commands_parser, common)
    succession_commands.register(commands_parser, common)
    reap_commands.register(commands_parser, common)
    metrics_commands.register(commands_parser, common)
    return parser


def main(argv: list) -> int:
    _use_utf8_output()
    try:
        args = build_parser().parse_args(argv)
    except _BadArgumentsExit as error:
        return emit({"ok": False, "code": "bad_args", "summary": error.message, "next": "orchestra_cli.py --help"})
    try:
        return emit(args.handler(args), getattr(args, "brief", False))
    except store.LockTimeoutError as error:
        return emit({"ok": False, "code": "lock_timeout", "summary": str(error)[:300],
                     "next": "another session is writing the run state; run the command again in a moment"})
    except config.ConfigError as error:
        return emit({"ok": False, "code": error.code, "summary": str(error)[:300], "next": error.next_step})
    except store.StoreError as error:
        return emit({"ok": False, "code": "store_unreadable", "summary": str(error)[:300],
                     "next": "fix or remove that file by hand; it is never overwritten while unreadable"})
    except OSError as error:
        return emit({"ok": False, "code": "store_io_error", "summary": str(error)[:300],
                     "next": "check that the projectops work folder is writable, then run the command again"})
    except Exception as error:  # last resort: the caller always gets JSON, never a traceback
        return emit({"ok": False, "code": "internal_error", "summary": f"{type(error).__name__}: {error}"[:300],
                     "next": "report it with pro-skill-bug (include the command that was run)"})


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
