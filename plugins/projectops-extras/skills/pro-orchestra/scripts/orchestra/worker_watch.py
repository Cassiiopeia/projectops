"""One watcher per run for all workers: the lead is woken only by a report, failure, stall or ended worker

watched.json: {tasks: watched ids, all: watch every held task, since: first watch, told: {task id: event key}}
An event is told once; a process holds watch.lock while it looks, so a second wait only adds its tasks.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

from . import app_state, self_upgrade, leases, ledger, limit_signals, roster, runtimes, stops, store
from .refusal import Refusal
from .statuses import ACTIVE_STATUSES, STATUS_INTERRUPTED, STATUS_TODO, STATUS_VERIFIED

WATCH_FILE_NAME = "watched.json"
WATCH_LOCK_NAME = "watch"
# Seconds between two looks, and how long after the first event others may join the same message
POLL_SECONDS = 20
SETTLE_SECONDS = 60
# A held task is stalled this long after its lease ended; a dispatched one that nobody claimed, this long after dispatch
STALL_GRACE_MINUTES = 5
UNCLAIMED_MINUTES = 15
# A worker that only waits on its own background command is told stalled after this long without a heartbeat
BACKGROUND_WAIT_LIMIT_MINUTES = 60
# While the app's agent list cannot be read nothing is told; after this long the lead hears it cannot be checked
UNREADABLE_LIMIT_MINUTES = 60


def _path(run: Path) -> Path:
    return run / WATCH_FILE_NAME


def add(run: Path, task_ids: list, watch_all: bool) -> None:
    """Remember what to watch; a running watcher reads it at its next look"""
    with store.locked(_path(run)):
        state = store.read_json(_path(run), {})
        state["tasks"] = sorted({*state.get("tasks", []), *task_ids})
        state["all"] = bool(state.get("all")) or watch_all
        state.setdefault("since", leases.now_text())
        state.setdefault("told", {})
        # A task asked for by name is told again even if an earlier event of it was
        for task_id in task_ids:
            state["told"].pop(task_id, None)
        state["cancelled"] = [] if watch_all else sorted(set(state.get("cancelled", [])) - set(task_ids))
        store.write_json(_path(run), state)


def cancel(run: Path, task_id: str | None) -> list:
    """Stop watching one task, or all of them (None) > the ids that were watched; nobody is told"""
    with store.locked(_path(run)):
        state = store.read_json(_path(run), {})
        watched = state.get("tasks", [])
        gone = watched if task_id is None else [item for item in watched if item == task_id]
        state["tasks"] = [item for item in watched if item not in gone]
        if task_id is None:
            state.update(all=False, cancelled=[])
        else:
            state["cancelled"] = sorted({*state.get("cancelled", []), task_id})
        store.write_json(_path(run), state)
    return gone


def is_held(task: dict) -> bool:
    """A worker has it, or a dispatch was made that no worker claimed yet"""
    return task["status"] in ACTIVE_STATUSES or (task["status"] == STATUS_TODO and bool(task.get("dispatched_at")))


def event_of(run: Path, task: dict) -> tuple[str, str] | None:
    """(event key, words for the lead) or None while the worker is simply working"""
    status = task["status"]
    if status == STATUS_VERIFIED:
        return None
    if status not in (STATUS_TODO, *ACTIVE_STATUSES):
        words = app_state.interrupted_words(task["id"]) if status == STATUS_INTERRUPTED else f"{task['id']} {status}"
        return f"{status}:{task.get('attempts', 0)}", words
    if status == STATUS_TODO:
        dispatched = task.get("dispatched_at")
        if dispatched and not leases.is_within_minutes(dispatched, UNCLAIMED_MINUTES):
            return f"unclaimed:{dispatched}", f"{task['id']} dispatched but not claimed"
        return None
    # Quiet because it queues for a lock, a wait job or a limit reset, or was told to rest: neither ended nor stalled
    if task.get("agent_id") and (app_state.waiting_for(run, task["agent_id"])
                                 or task["agent_id"] in app_state.reset_waiting_ids(run)
                                 or task["agent_id"] in app_state.told_to_rest_ids(run)):
        return None
    agent_id = task.get("agent_id")
    if agent_id and app_state.closed_ids(run, [agent_id]):
        return f"closed:{task.get('attempts', 0)}", app_state.closed_words([(task, agent_id)])
    if _has_worker_ended(run, task):
        # Archived sessions are interrupted before this look, so the session here is alive and only not working
        return f"ended:{task.get('attempts', 0)}", (
            f"{task['id']} worker is not working and has not reported (status {status}); last step: "
            f"{task.get('last_step') or 'none recorded'}. Read it or send it a prompt; resting on purpose: "
            f"orchestra_cli.py watch --rest {agent_id} --until HH:MM")
    lease = task.get("lease_until")
    moment = leases.parse_timestamp(lease)
    overdue_seconds = (datetime.now(timezone.utc) - moment).total_seconds() if moment else 0
    if overdue_seconds <= STALL_GRACE_MINUTES * 60:
        return None
    # Asked at every overdue look, so that a readable one in between ends the run of unreadable ones
    unreadable_since = _unreadable_since(run, task)
    if _is_still_at_work(run, task, overdue_seconds):
        return None
    if unreadable_since is None:
        return f"stalled:{lease}", f"{task['id']} stalled (no heartbeat since its lease ended)"
    if time.time() - unreadable_since < UNREADABLE_LIMIT_MINUTES * 60:
        return None                 # unknown is not "nothing": looked at again next time
    return f"unchecked:{lease}", (f"{task['id']} cannot be checked (the app's agent list has not been readable "
                                  f"for {UNREADABLE_LIMIT_MINUTES} minutes)")


def _unreadable_since(run: Path, task: dict) -> float | None:
    """Epoch of the first look in a row that could not read the agent list; None when it was read
    Only a runtime that reports activity (last_updates) can be unreadable. Kept as watched.json unreadable: {task: [lease, epoch]}
    """
    agent = roster.agent_by_id(run, task["agent_id"]) if task.get("agent_id") else None
    runtime = runtimes.get(agent.runtime) if agent and agent.runtime else None
    last_updates = getattr(runtime, "last_updates", None)
    is_unreadable = bool(last_updates) and last_updates() is None
    with store.locked(_path(run)):
        state = store.read_json(_path(run), {})
        marks = state.get("unreadable", {})
        mark = marks.get(task["id"])
        if not is_unreadable:
            if marks.pop(task["id"], None):
                store.write_json(_path(run), {**state, "unreadable": marks})
            return None
        if not mark or mark[0] != task.get("lease_until"):
            mark = marks[task["id"]] = [task.get("lease_until"), time.time()]
            store.write_json(_path(run), {**state, "unreadable": marks})
    return mark[1]


def _is_still_at_work(run: Path, task: dict, overdue_seconds: float) -> bool:
    """A missed heartbeat alone is not a stall: the session still writes, has a turn running, or waits on its
    background command or its own timer. A turn with no update for BACKGROUND_WAIT_LIMIT_MINUTES counts as stuck
    """
    agent = roster.agent_by_id(run, task["agent_id"]) if task.get("agent_id") else None
    if agent is None:
        return False
    transcript = limit_signals.transcript_of(agent, store.root_of(run))
    if transcript and time.time() - transcript.stat().st_mtime < STALL_GRACE_MINUTES * 60:
        return True
    runtime = runtimes.get(agent.runtime) if agent.runtime else None
    if runtime is None:
        return False
    # A session bound by claim --session has no runtime_ref: its agent id is the ref
    ref = app_state.ref_of(agent)
    running_since = getattr(runtime, "running_since", None)
    running = running_since() if running_since else None
    if running and ref in running and time.time() - running[ref] < BACKGROUND_WAIT_LIMIT_MINUTES * 60:
        return True
    timer_refs = getattr(runtime, "timer_refs", None)
    waiting = (runtime.background_refs() or set()) | ((timer_refs() or set()) if timer_refs else set())
    if ref not in waiting:
        return False
    # The wait is timed from the session's last move, not from the lease: work sent on by a message renews no lease
    last_updates = getattr(runtime, "last_updates", None)
    moves = [(last_updates() or {}).get(ref) if last_updates else None,
             transcript.stat().st_mtime if transcript else None]
    last_move = max((moment for moment in moves if moment), default=None)
    quiet_seconds = overdue_seconds if last_move is None else time.time() - last_move
    return quiet_seconds < BACKGROUND_WAIT_LIMIT_MINUTES * 60


def _has_worker_ended(run: Path, task: dict) -> bool:
    """The worker's runtime lists it as no longer working (unknown counts as still working)"""
    agent = roster.agent_by_id(run, task["agent_id"]) if task.get("agent_id") else None
    runtime = runtimes.get(agent.runtime) if agent and agent.runtime else None
    states = runtime.live_states() if runtime and agent.runtime_ref else None
    return isinstance(states, dict) and states.get(agent.runtime_ref) is False


def look(run: Path) -> tuple[list, bool]:
    """One look > (new events as (task id, key, words), whether anything is left to watch)"""
    app_state.interrupt_ended_owners(run)
    app_state.tell_lost_locks(run)
    with store.locked(_path(run)):
        state = store.read_json(_path(run), {})
        watched, told = set(state.get("tasks", [])), state.get("told", {})
        cancelled = set(state.get("cancelled", []))
        tasks = {task["id"]: task for task in ledger.list_tasks(run)}
        if state.get("all"):
            since = leases.parse_timestamp(state.get("since"))
            for task_id, task in tasks.items():
                ended = leases.parse_timestamp((task.get("metrics") or {}).get("ended"))
                # Also a task that began and ended while no watcher was running
                if is_held(task) or (ended and since and ended >= since):
                    watched.add(task_id)
            watched -= cancelled
            state["tasks"] = sorted(watched)
            store.write_json(_path(run), state)
    events, is_pending = [], False
    for task_id in sorted(watched):
        task = tasks.get(task_id)
        if task is None or stops.is_stopped(run, task_id=task_id):
            continue
        event = event_of(run, task)
        if event and told.get(task_id) != event[0]:
            events.append((task_id, *event))
        if task["status"] in (STATUS_TODO, *ACTIVE_STATUSES):
            is_pending = True
    return _as_one_closed_message(events, tasks), is_pending


def _as_one_closed_message(events: list, tasks: dict) -> list:
    """Sessions found closed together are one message: its words go on the first, the others carry none"""
    closed = [task_id for task_id, key, _ in events if key.startswith("closed:")]
    if len(closed) < 2:
        return events
    words = app_state.closed_words([(tasks[task_id], tasks[task_id]["agent_id"]) for task_id in closed])
    return [(task_id, key, (words if task_id == closed[0] else "") if task_id in closed else text)
            for task_id, key, text in events]


def mark_told(run: Path, events: list) -> None:
    with store.locked(_path(run)):
        state = store.read_json(_path(run), {})
        state.setdefault("told", {}).update({task_id: key for task_id, key, _ in events})
        store.write_json(_path(run), state)


def watch(run: Path, deliver, is_silenced, is_once: bool) -> dict:
    """Look until something happens > deliver(words) once per batch; is_once ends after the first batch (--here)
    A second watcher of the run does nothing: the first reads the added tasks itself
    """
    # A detached watcher waits out a --here watcher of a replaced lead, which leaves at its next look
    patience = 0 if is_once else POLL_SECONDS * 2
    try:
        with store.locked(run / WATCH_LOCK_NAME, patience):
            return _watch_loop(run, deliver, is_silenced, is_once)
    except store.LockTimeoutError:
        return {"ok": True, "summary": "a watcher of this run already runs and now watches these tasks too",
                "already_watching": True}


def _watch_loop(run: Path, deliver, is_silenced, is_once: bool) -> dict:
    told_all = []
    while True:
        # The detached watcher moves to a newer release; what was told is on disk
        if not is_once and self_upgrade.switch(["wait", "--run-watch", "--run", run.name]):
            return {"ok": True, "summary": "a newer release took over"}
        events, is_pending = look(run)
        if events and SETTLE_SECONDS and is_pending:
            # An event can be gone by the second look (verified, session back): then nothing is said
            time.sleep(SETTLE_SECONDS)
            events, is_pending = look(run)
        if events:
            if is_silenced():
                return {"ok": True, "summary": "stopped or closed: nobody is told"}
            words = "; ".join(words for _, _, words in events if words)
            deliver(words)
            mark_told(run, events)
            told_all.append(words)
            if is_once:
                break
        if not is_pending:
            break
        if is_silenced():
            return {"ok": True, "summary": "stopped or closed: nobody is told"}
        time.sleep(POLL_SECONDS)
    return {"ok": True, "summary": "; ".join(told_all) or "nothing left to watch"}
