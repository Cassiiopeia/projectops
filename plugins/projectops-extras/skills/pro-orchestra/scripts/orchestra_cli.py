#!/usr/bin/env python3
"""orchestra_cli: pro-orchestra — run state (ledger of tasks, roster of agents) for one lead agent and its workers
Output is always JSON (ok, code, summary, next) and the exit code is 0 whenever JSON was printed. Standard library only
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from orchestra import (agent_ids, first_run, notes, package, app_state, standstill, time_breakdown, statuses, assign_commands, handover_commands, batch_dispatch, close_commands, config, decision_commands, dispatch_commands, gc_commands, group_commands, groups, inbox, ledger as run_ledger, model_seats, run_lookup, session_model,  # noqa: E402
                       init_commands, lead_state, ledger_commands, next_commands, review_commands, review_diff_commands, machine_commands, message_commands, metrics_commands, project,
                       reap_commands, style_commands, roster_commands, router_commands, run_context, setup_commands, store, strings,
                       succession_commands, wait_commands, watch_commands, watcher, anomalies, find_commands, restore_commands, capability_check,
                       lock_commands, stop_commands, overlap)
from orchestra.brief import one_line  # noqa: E402
from orchestra.defaults import LEAD_ROLE_NAME  # noqa: E402
from orchestra.json_arguments import (BadArgumentsExit, JsonArgumentParser, bad_args_response, write_line, render_fields,  # noqa: E402
                                      split_output_options)

# --brief keeps these keys, and these identifying keys inside list rows
BRIEF_KEYS = ("ok", "code", "summary", "next", "error", "hint", "warning", "warnings", "project", "run_id", "lead_role", "lead",
              "task_counts", "unhandled_messages", "task_id", "status", "action", "role", "agent", "mode", "route_reason",
              "profile", "model", "gates", "rules", "repository_rules", "brief_bytes", "entry", "chosen", "skipped", "max_tier", "moved", "replaced_ids", "can_dispatch", "runtime", "agent_id", "call", "brief_path", "decision_id",
              "kind", "sender", "receiver", "receiver_agent_id", "messages_since_status_change", "reason", "trigger",
              "successor", "successor_agent_name", "message", "wait_command", "resume_command", "handoff_path", "handoff", "old_lead_message",
              "is_downgrade", "term", "package", "stop_call", "note_id", "inbox_id", "files", "stopped", "is_held", "messages", "phase", "counts", "compare_run_id", "is_applied", "written", "answers",
              "project_layer_missing", "recommended_project", "transcript", "closed_at", "is_forced", "worktrees",
              "previous_run_id", "step", "is_done", "calls", "connect", "missing", "machine", "problem",
              "first_use", "group", "commit", "state", "is_finished", "is_passed", "missing_platforms", "outcome", "table_markdown", "jobs", "name")
# What names a row comes first: a row without its id or name cannot be used
BRIEF_ROW_KEYS = ("id", "name", "run_id", "project", "open_runs", "alias", "profile_alias", "grant", "os", "is_online", "is_ready", "stands_still",
                  "run_name", "is_stale", "title", "kind", "status", "owner_role", "role", "agent_id", "session_id", "runtime", "profile",
                  "key", "value", "source", "time", "reason", "task_id", "question", "action", "task_ids", "status_call", "call",
                  "parent", "to_parent", "resume", "retry_action", "count", "text", "options", "recommended",
                  "machine", "group", "outcome", "check", "results", "state", "where", "code")
# Lists --brief leaves out whole (status shows the counts instead of every task)
BRIEF_DROPPED_LISTS = ("tasks",)
# Task statuses in lifecycle order for the counts line; statuses not listed follow in alphabetical order
STATUS_DISPLAY_ORDER = ("todo", "claimed", "running", "reported", "verified", "failed", "interrupted", "cancelled")
# Longest cell text in the markdown table
TABLE_CELL_MAX_CHARACTERS = 60
# Tasks in these statuses are closed: status lists them only with --all, task_counts still counts them
CLOSED_TASK_STATUSES = ("verified", "cancelled")
# Open user requests status lists, oldest first; the rest are only counted
STATUS_REQUEST_LIMIT = 5


# --field / --fields of this run (set by main, read by emit)
_output_fields = None
# `lock take | wait | run`: the lock command of this run, whose exit status carries the verdict (set by main, read by emit)
_lock_command = None
# Exit status of a lock that was not granted
LOCK_REFUSED_EXIT = 3


def emit(payload: dict, is_brief: bool = False) -> int:
    """Print the JSON answer. Exit 0 for ok and not ok alike: the verdict is in `ok`, so no harness drops stdout
    Except `lock take` / `lock wait` / `machine seat take`: exit 3 when not granted, so `lock take x && build` never builds without it
    `lock run`: the command's exit status (3: not granted); the JSON goes to stderr, stdout stays the command's
    """
    payload.setdefault("ok", True)
    payload.setdefault("code", "ok" if payload["ok"] else "error")
    payload.setdefault("summary", None)
    payload.setdefault("next", None)
    if _output_fields is not None and payload["ok"]:
        text, _is_found = render_fields(payload, _output_fields)
        write_line(text)
        return 0
    if is_brief:
        payload = _brief(payload)
    # "ok" first and spelled as before compact output (`{"ok": true,`): scripts match that text
    body = json.dumps({"ok": payload["ok"], **payload}, ensure_ascii=False, default=str, separators=(",", ":"))
    stream = sys.stderr if _lock_command == "run" else sys.stdout
    write_line(body.replace('{"ok":', '{"ok": ', 1), stream)
    if _lock_command is None:
        return 0
    return payload.get("command_exit", 0 if payload["ok"] else LOCK_REFUSED_EXIT)


def _brief(payload: dict) -> dict:
    kept = {key: value for key, value in payload.items() if key in BRIEF_KEYS}
    for key, value in payload.items():
        if key in BRIEF_DROPPED_LISTS:
            continue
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


# status

def cmd_status(args) -> dict:
    """The run (--run, else current): lead first (any session can find it), then task counts, then a short table of roles and tasks"""
    return run_context.in_run(args, lambda context: _status_of_run(context, args.is_all))


def _status_of_run(context: run_context.RunContext, is_all: bool = False) -> dict:
    texts, run, run_id, project_info = context.texts, context.run, context.run_id, context.project_info
    watcher.ensure_started(run, context.effective)
    # run.json, ledger and roster change under their locks (run.json only at close), so they are read under them too
    run_meta = store.read_json_locked(run / store.RUN_FILE_NAME, {})
    ledger = store.read_json_locked(run / store.LEDGER_FILE_NAME, store.new_ledger())
    roster = store.read_json_locked(run / store.ROSTER_FILE_NAME, store.new_roster())

    saved_tasks = ledger.get("tasks") if isinstance(ledger.get("tasks"), list) else []
    saved_roles = roster.get("roles") if isinstance(roster.get("roles"), dict) else {}
    # Ids stored short are shown as the full ones, like every other reader
    for entry in [*saved_tasks, *saved_roles.values()]:
        if isinstance(entry, dict) and entry.get("agent_id"):
            entry["agent_id"] = agent_ids.expand(entry["agent_id"])
    task_rows = [_task_row(task) for task in saved_tasks if isinstance(task, dict)]
    role_rows = [_role_row(name, entry) for name, entry in saved_roles.items() if isinstance(entry, dict)]
    task_counts = _count_by_status(task_rows)
    lead_row = next((row for row in role_rows if row["role"] == LEAD_ROLE_NAME), None)
    handover = lead_state.read_state(run)
    unstarted = run_ledger.unstarted_tasks(run)
    summary_lines = [_lead_line(texts, lead_row), *_handover_lines(texts, handover), *_other_roles_lines(texts, role_rows),
                     _task_counts_line(texts, task_counts), *([batch_dispatch.unstarted_line(unstarted)] if unstarted else [])]
    # A portfolio run: one line per listed project; their own project runs are left alone and only named
    project_rows = _portfolio_rows(run_meta)
    project_lines = [texts.text("status.project_line", project=row["project"], runs=", ".join(row["open_runs"]) or "-")
                     for row in project_rows]
    summary_lines += project_lines
    # What stands still comes before everything else
    stopped = standstill.lines(run)
    seat_rows = model_seats.rows(context.effective)
    seat_lines = model_seats.lines(texts, seat_rows)
    seat_field = {"model_seats": seat_rows} if seat_rows else {}
    stopped_field = {"standstill": stopped} if stopped else {}
    saved_agents = roster.get("agents") if isinstance(roster.get("agents"), dict) else {}
    wrong_models = session_model.mismatches(run, project_info.root, [task for task in saved_tasks if isinstance(task, dict)], saved_agents)
    wrong_model_lines = [texts.text("status.model_mismatch", **row) for row in wrong_models]
    if wrong_models:
        stopped_field["model_mismatch"] = wrong_models
    watchers = watcher.running_versions(run)
    watcher_line = texts.text("status.watchers", computer=watchers["computer"] or "-", run=", ".join(watchers["run"]) or "-")
    spent = time_breakdown.per_task(run, [task for task in saved_tasks if isinstance(task, dict)])
    time_lines = time_breakdown.lines(spent)
    run_repo = str(project_info.root)
    shared = overlap.shared_files([task for task in saved_tasks if isinstance(task, dict)], run_repo)
    shared_lines = [texts.text("status.shared_files", tasks=" + ".join(pair["task_ids"]), repo=pair["repo"],
                               files=", ".join(pair["files"])) for pair in shared]
    shared_field = {"overlaps": shared} if shared else {}
    requests = notes.open_requests(run)
    request_lines = _request_lines(texts, requests, notes.done_count(run)) if requests else []
    request_field = {"open_user_requests": len(requests)} if requests else {}
    summary_lines = [*stopped, *wrong_model_lines, *summary_lines, *shared_lines, *request_lines, *seat_lines, *time_lines, watcher_line]
    project_field = {"projects": project_rows} if project_rows else {}
    other_run = context.other_run.label if context.other_run else None
    if not is_all:
        # What the next step needs: each open task's id, status, holder, its files while held and last sign of life
        return {"ok": True, "code": "ok", **stopped_field, **seat_field, "project": project_info.key, "run_id": run_id, "lead": lead_row,
                **request_field, **shared_field, **({"succession": handover} if handover else {}), "task_counts": task_counts, "watchers": watchers, **project_field,
                "tasks": [{**_open_task_row(run, task, run_repo), **({"time_min": spent[task["id"]][0]} if task.get("id") in spent else {})}
                          for task in saved_tasks
                          if isinstance(task, dict) and task.get("status") not in CLOSED_TASK_STATUSES],
                **({"unstarted": unstarted} if unstarted else {}), **({"other_run": other_run} if other_run else {}),
                "unhandled_messages": len(inbox.unhandled(run)),
                "summary": "\n".join([*stopped, *wrong_model_lines, _lead_line(texts, lead_row), *_handover_lines(texts, handover),
                                      _task_counts_line(texts, task_counts),
                                      *([batch_dispatch.unstarted_line(unstarted)] if unstarted else []), *shared_lines, *request_lines, *project_lines, *seat_lines, *time_lines, watcher_line]),
                "next": "status --all adds closed tasks, titles, roles and a table"}

    return {"ok": True, "code": "ok", **stopped_field, **seat_field, **request_field, **shared_field, "project": project_info.key, "run_id": run_id, "goal": run_meta.get("goal"),
            "lead": lead_row, "succession": handover, "task_counts": task_counts, "roles": role_rows, "tasks": task_rows, **project_field,
            "unstarted": unstarted, "watchers": watchers,
            "table_markdown": _table_markdown(role_rows, task_rows),
            "name": run_meta.get("name"), "other_run": other_run, "unhandled_messages": len(inbox.unhandled(run)),
            "summary": "\n".join(summary_lines), "next": None}


def _request_lines(texts, requests: list, done: int) -> list:
    """The count, then the oldest open user requests with their age"""
    rows = [f"- {note['id']} [{note.get('kind')}] {one_line(note.get('text'), notes.REQUEST_LINE_MAX_CHARACTERS)}{notes.link_text(note)} "
            f"({package.age_of(note.get('time'))})" for note in requests[:STATUS_REQUEST_LIMIT]]
    return [texts.text("status.user_requests", count=len(requests), done=done), *rows]


def _open_task_row(run, task: dict, run_repo: str) -> dict:
    metrics = task.get("metrics") or {}
    is_held = task.get("status") in statuses.ACTIVE_STATUSES and task.get("agent_id")
    waiting = app_state.waiting_for(run, task["agent_id"]) if is_held else None
    return {"id": task.get("id"), "status": task.get("status"), "agent_id": task.get("agent_id"),
            **({"waiting": waiting} if waiting else {}),
            **({"repo": task.get("repo") or run_repo, "files": task.get("scope")} if is_held else {}),
            **({"priority": task["priority"]} if task.get("priority") not in (None, "normal") else {}),
            "last_activity": task.get("last_seen") or metrics.get("ended") or metrics.get("started")}


def _task_row(task: dict) -> dict:
    return {"id": task.get("id"), "title": task.get("title"), "kind": task.get("kind"),
            "status": task.get("status"), "owner_role": task.get("owner_role"),
            **({"machine": groups.machine_name(task), "group": groups.group_id_of(task)} if task.get("commit") else {})}


def _portfolio_rows(run_meta: dict) -> list:
    listed = run_meta.get(run_lookup.PROJECTS_KEY)
    if run_meta.get(run_lookup.PORTFOLIO_KEY) is not True or not isinstance(listed, dict):
        return []
    return [{"project": key, "open_runs": [record.label for record in run_lookup.open_runs(run_lookup.runs_of(key))
                                           if not record.is_portfolio]} for key in sorted(listed)]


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


def _other_roles_lines(texts: strings.Strings, role_rows: list) -> list:
    """One line with every role besides the lead (a registered child holds its role here); nothing when there is none"""
    items = [texts.text("status.role_item", role=row["role"], agent_id=row["agent_id"] or "?")
             for row in role_rows if row["role"] != LEAD_ROLE_NAME]
    return [texts.text("status.roles", roles=", ".join(items))] if items else []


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
            [(row["role"], row["agent_id"], row["runtime"], row["profile"]) for row in role_rows]))
    if task_rows:
        sections.append(_markdown_table(
            ("task", "kind", "status", "owner", "title"),
            [(_task_label(row), row["kind"], row["status"], row["owner_role"], row["title"]) for row in task_rows]))
    return "\n\n".join(sections)


def _task_label(row: dict) -> str:
    """t3, or t3 (g1 mac) for a task whose worker runs on a fixed commit somewhere"""
    place = " ".join(part for part in (row.get("group"), row.get("machine")) if part)
    return f"{row['id']} ({place})" if place else row["id"]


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
    """Every setting of this project with its value and the layer it comes from (default, user, project, personal)
    --run: the project of that run (found from any folder); without it the project of this folder, run or no run
    """
    texts = strings.Strings(strings.language(args.lang))
    if args.run:
        located = run_context.locate_run(args)
        if isinstance(located, dict):
            return located
        project_info = located.project_info
    else:
        project_info = project.detect(Path.cwd())
    effective = config.load(project_info)
    key_rows = [{"key": key, "value": value, "source": source} for key, value, source in effective.leaf_rows()]
    key_rows += [{"key": f"style.gates.{action}", "value": level, "source": effective.style.gate_sources[action]}
                 for action, level in effective.style.gates.items()]
    payload = {"ok": True, "code": "ok", "project": project_info.key, "keys": key_rows,
               "table_markdown": _effective_table(key_rows),
               "summary": _effective_summary(texts, project_info.key, key_rows), "next": None}
    if effective.project_alias_keys:
        payload["warning"] = texts.text("effective.alias_in_project", keys=", ".join(effective.project_alias_keys))
    if effective.style.warnings:
        payload["warnings"] = [detail for _code, detail in effective.style.warnings]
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
    common.add_argument("--lang", help="ko or en for the text in answers (default: en)")
    common.add_argument("--brief", action="store_true", help="keep only summary keys")
    commands_parser = parser.add_subparsers(dest="command", required=True, parser_class=JsonArgumentParser)

    setup_commands.register(commands_parser, common)
    init_commands.register(commands_parser, common)

    run_option = run_context.run_option_parser()
    status = commands_parser.add_parser("status", parents=[common, run_option], help="current lead, task counts and open tasks")
    status.add_argument("--all", dest="is_all", action="store_true", help="everything: closed tasks, titles, roles and a table")
    status.set_defaults(handler=cmd_status)

    effective = commands_parser.add_parser("effective", parents=[common, run_option],
                                           help="every setting of this project with its value and source layer")
    effective.set_defaults(handler=cmd_effective)

    ledger_commands.register(commands_parser, common)
    review_commands.register(commands_parser, common)
    next_commands.register(commands_parser, common)
    machine_commands.register(commands_parser, common)
    group_commands.register(commands_parser, common)
    roster_commands.register(commands_parser, common)
    router_commands.register(commands_parser, common)
    dispatch_commands.register(commands_parser, common)
    message_commands.register(commands_parser, common)
    from orchestra import run_rules
    run_rules.register(commands_parser, common)
    decision_commands.register(commands_parser, common)
    succession_commands.register(commands_parser, common)
    handover_commands.register(commands_parser, common)
    reap_commands.register(commands_parser, common)
    metrics_commands.register(commands_parser, common)
    close_commands.register(commands_parser, common)
    style_commands.register(commands_parser, common)
    assign_commands.register(commands_parser, common)
    wait_commands.register(commands_parser, common)
    watch_commands.register(commands_parser, common)
    find_commands.register(commands_parser, common)
    review_diff_commands.register(commands_parser, common)
    restore_commands.register(commands_parser, common)
    lock_commands.register(commands_parser, common)
    stop_commands.register(commands_parser, common)
    gc_commands.register(commands_parser, common)
    anomalies.register(commands_parser, common)
    capability_check.register(commands_parser, common)
    return parser


def main(argv: list) -> int:
    global _output_fields, _lock_command
    argv = list(sys.argv[1:] if argv is None else argv)
    # What follows `--` of lock run belongs to the command, options included
    run_command = []
    if argv[:2] == ["lock", "run"] and "--" in argv:
        separator = argv.index("--")
        argv, run_command = argv[:separator], argv[separator + 1:]
    argv, _output_fields = split_output_options(argv)
    _lock_command = argv[1] if argv[:2] in (["lock", "take"], ["lock", "wait"], ["lock", "run"]) else None
    if argv[:3] == ["machine", "seat", "take"]:
        _lock_command = "take"
    _use_utf8_output()
    # usage-guard and GitHub answers are read here as data: a first-use card in one would never reach a person
    first_run.keep_cards_from_children()
    try:
        args = build_parser().parse_args(argv)
        args.run_command = run_command
    except BadArgumentsExit as error:
        return emit(bad_args_response(error))
    try:
        refused = agent_ids.resolve_arguments(args)
        if refused:
            return emit({"ok": False, "code": refused.code, "details": refused.details,
                         "summary": f"{refused.details['given']} is not exactly one session: "
                         + (", ".join(refused.details["candidates"]) or "none listed"),
                         "next": "pass the full session id"})
        return emit(args.handler(args), getattr(args, "brief", False))
    except store.LockTimeoutError as error:
        return emit({"ok": False, "code": "lock_timeout", "summary": str(error)[:300],
                     "next": "another session is writing the run state; run the command again in a moment"})
    except config.ConfigError as error:
        return emit({"ok": False, "code": error.code, "summary": str(error)[:300], "next": error.next_step})
    except store.StoreError as error:
        return emit({"ok": False, "code": "store_unreadable", "summary": str(error)[:300],
                     "next": "orchestra_cli.py restore shows the copy of a damaged run file; any other file: fix or remove it by hand"})
    except OSError as error:
        return emit({"ok": False, "code": "store_io_error", "summary": str(error)[:300],
                     "next": "check that the projectops work folder is writable, then run the command again"})
    except Exception as error:  # last resort: the caller always gets JSON, never a traceback
        return emit({"ok": False, "code": "internal_error", "summary": f"{type(error).__name__}: {error}"[:300],
                     "next": "report it with pro-skill-bug (include the command that was run)"})


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
