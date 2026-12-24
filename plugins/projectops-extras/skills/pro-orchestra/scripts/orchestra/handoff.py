"""handoff.md: what a successor needs to take over a run, generated from the ledger, roster, decisions and message log
Always rewritten whole, never edited by hand; orchestra_cli.py status shows the live state, this file is a snapshot
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from . import inbox, decisions, groups, ledger, messages, notes, roster, run_rules, store
from .brief import one_line
from .leases import now_text
from .projectops_paths import log_dir

HANDOFF_FILE_NAME = "handoff.md"
# Its changes are the watcher's own bookkeeping, nothing a successor reads
WATCHER_FILE_NAME = "watcher.json"
# Messages listed from the log (newest last)
RECENT_MESSAGES_SHOWN = 10
# Tasks in these statuses need nothing more from the lead
CLOSED_STATUSES = (ledger.STATUS_VERIFIED, ledger.STATUS_CANCELLED, ledger.STATUS_SPLIT)
NONE_TEXT = "None."
# Longest text of one value (title, question, summary) in the file
VALUE_MAX_CHARACTERS = 200


def write_handoff(run: Path) -> Path:
    """handoff.md in the run folder (atomic replace); returns its path"""
    run = Path(run)
    path = run / HANDOFF_FILE_NAME
    store.write_text(path, _render(run))
    return path


def renew_if_changed(run: Path) -> bool:
    """Write handoff.md again when something of the run changed after it, so it is never older than the last event"""
    run = Path(run)
    path = run / HANDOFF_FILE_NAME
    changed = max((item.stat().st_mtime_ns for item in run.glob("*.json") if item.name != WATCHER_FILE_NAME), default=0)
    if path.is_file() and path.stat().st_mtime_ns >= changed:
        return False
    write_handoff(run)
    return True


# Rendering

def _render(run: Path) -> str:
    tasks = ledger.list_tasks(run)
    sections = [
        f"# Handoff for run {run.name}\n\nWritten {now_text()}. A snapshot: orchestra_cli.py status shows the live state.",
        _section("Goal", [_goal_of(run)]),
        _section("Open tasks", _task_lines(tasks), _closed_task_line(tasks)),
        _section("Open decisions", _decision_lines(run)),
        _section("Notes of the leads", [f"- [{note.get('kind')}] {one_line(note.get('text'))} ({note.get('time')})"
                                        for note in notes.all_notes(run)]),
        _section("Messages nobody handled", [f"- {entry['id']} {entry.get('from')} {entry.get('kind')}: "
                                             f"{one_line(entry.get('text'), VALUE_MAX_CHARACTERS)}"
                                             for entry in inbox.unhandled(run)]),
        _section("Run rules (every lead and worker follows them)", _rule_lines(run)),
        _section("Roster", _roster_lines(run)),
        _section(f"Last {RECENT_MESSAGES_SHOWN} messages", _message_lines(run)),
    ]
    return "\n\n".join(sections) + "\n"


def _section(title: str, lines: list, closing_line: Optional[str] = None) -> str:
    body = lines or [NONE_TEXT]
    if closing_line:
        body = [*body, "", closing_line]
    return "\n".join([f"## {title}", *body])


def _goal_of(run: Path) -> str:
    goal = store.read_json(run / store.RUN_FILE_NAME, {}).get("goal")
    return one_line(goal, VALUE_MAX_CHARACTERS) if goal else "No goal was set for this run."


def _task_lines(tasks: list) -> list:
    return [_task_line(task) for task in tasks if task.get("status") not in CLOSED_STATUSES]


def _task_line(task: dict) -> str:
    parts = [f"- {task['id']} [{task.get('status')}] {task.get('kind')}: {one_line(task.get('title'), VALUE_MAX_CHARACTERS)}"]
    if task.get("agent_id"):
        owner = ", ".join(one_line(value) for value in (task.get("agent_id"), task.get("runtime"), task.get("profile")) if value)
        parts.append(f"owner {task.get('owner_role') or 'worker'} ({owner})")
    if task.get("machine") or groups.group_id_of(task):
        parts.append(f"on {groups.machine_name(task)}" + (f", group {groups.group_id_of(task)}" if groups.group_id_of(task) else ""))
    if task.get("held"):
        parts.append("held back from auto next")
    if task.get("locks"):
        parts.append("needs " + ", ".join(one_line(name) for name in task["locks"]))
    parts.append("scope " + ", ".join(one_line(entry) for entry in task.get("scope") or []))
    resume = {key: value for key, value in (task.get("resume") or {}).items() if value}
    if resume:
        parts.append("resume " + ", ".join(f"{key} {one_line(value)}" for key, value in resume.items()))
    return "; ".join(parts)


def _closed_task_line(tasks: list) -> Optional[str]:
    closed_ids = [task["id"] for task in tasks if task.get("status") in CLOSED_STATUSES]
    return f"Closed ({len(closed_ids)}): {', '.join(closed_ids)}" if closed_ids else None


def _decision_lines(run: Path) -> list:
    lines = []
    for decision in decisions.list_open_decisions(run):
        about = f" ({decision['task_id']})" if decision.get("task_id") else ""
        lines.append(f"- {decision['id']}{about}: {one_line(decision.get('question'), VALUE_MAX_CHARACTERS)}")
    return lines


def _rule_lines(run: Path) -> list:
    """The owner's run-wide instructions, so a new lead cannot miss what it must not do"""
    return [f"- {rule}" for rule in run_rules.rules_of(run)]


def _roster_lines(run: Path) -> list:
    """Role holders first, then the other agents (workers and sub-agents) with their parent and lease"""
    saved = roster.snapshot(run)
    lines = [f"- role {role}: {_agent_text(holder.get('agent_id'), holder)}, since {holder.get('since')}{_previous_holder_text(holder)}"
             for role, holder in saved["roles"].items()]
    holder_ids = {holder.get("agent_id") for holder in saved["roles"].values()}
    for agent_id, entry in saved["agents"].items():
        if agent_id in holder_ids:
            continue
        parent = f", under {one_line(entry['parent'])}" if entry.get("parent") else ""
        lease = f", lease until {entry['lease_until']}" if entry.get("lease_until") else ""
        lines.append(f"- agent {_agent_text(agent_id, entry)}{parent}{lease}")
    return lines


def _previous_holder_text(holder: dict) -> str:
    """, before it: <agent> (runtime, profile) until <time>; the last earlier holder only"""
    history = holder.get("history")
    previous = history[-1] if isinstance(history, list) and history and isinstance(history[-1], dict) else None
    if previous is None:
        return ""
    return f", before it {_agent_text(previous.get('agent_id'), previous)} until {previous.get('until')}"


def _agent_text(agent_id, entry: dict) -> str:
    """id (runtime, profile), session <id>"""
    details = [one_line(value) for value in (entry.get("runtime"), entry.get("profile")) if value]
    session = f", session {one_line(entry['session_id'])}" if entry.get("session_id") else ""
    return one_line(agent_id) + (f" ({', '.join(details)})" if details else "") + session


def _message_lines(run: Path) -> list:
    return [f"- {one_line(entry.get('time'))} {one_line(entry.get('sender'))} > {one_line(entry.get('receiver'))} "
            f"({one_line(entry.get('kind'))}" + (f", {one_line(entry['task'])}" if entry.get("task") else "")
            + f"): {one_line(entry.get('body'), VALUE_MAX_CHARACTERS)}"
            for entry in _recent_messages(run)]


def _recent_messages(run: Path) -> list:
    """The last log lines of this run (the log holds every run of the project, so lines are matched by run id)"""
    log_path = log_dir(store.SKILL_FOLDER_NAME) / store.project_key_of(run) / messages.LOG_FILE_NAME
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    entries = []
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("run") == run.name:
            entries.append(entry)
    return entries[-RECENT_MESSAGES_SHOWN:]
