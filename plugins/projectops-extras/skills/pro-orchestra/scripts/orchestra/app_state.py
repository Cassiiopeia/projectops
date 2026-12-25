"""What the app says about the run's agents (closed for good, working) and what a quiet worker waits for
Asked from the runtime's own list; an app that cannot be asked, or an agent it does not list, counts as neither
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Optional

from .leases import has_passed
from . import computer_locks, ledger, reaper, roster, runtimes, statuses, stops, store


def ref_of(agent: roster.AgentRef) -> str:
    """The id the runtime's own list knows the agent by"""
    return agent.runtime_ref or agent.agent_id


def _listed(run: Path, agent_ids, method_name: str) -> dict:
    """{agent id: (runtime answer of method_name, ref)}; each runtime is asked once"""
    asked: dict = {}
    found: dict = {}
    for agent_id in agent_ids:
        runtime, ref = _runtime_and_ref(run, agent_id)
        if runtime is None:
            continue
        if runtime.name not in asked:
            asked[runtime.name] = getattr(runtime, method_name)()
        if asked[runtime.name] is not None:
            found[agent_id] = (asked[runtime.name], ref)
    return found


def _runtime_and_ref(run: Path, agent_id: str) -> tuple:
    """From the roster; a worker that claimed without a session is only in the ledger, which names its runtime"""
    agent = roster.agent_by_id(run, agent_id)
    if agent is not None and agent.runtime:
        return runtimes.get(agent.runtime), ref_of(agent)
    name = next((task["runtime"] for task in reversed(ledger.list_tasks(run))
                 if task.get("agent_id") == agent_id and task.get("runtime")), None)
    runtime = runtimes.get(name) if name else None
    return (runtime, agent_id) if runtime is not None and runtime.is_agent_id_runtime_ref else (None, None)


def ended_ids(run: Path, agent_ids) -> set:
    """Of these agents, the ones ended for good (archived, exited)"""
    return {agent_id for agent_id, (ended, ref) in _listed(run, agent_ids, "ended_refs").items() if ref in ended}


def closed_ids(run: Path, agent_ids) -> set:
    """Of these agents, the ones whose session is closed but can be resumed"""
    return {agent_id for agent_id, (closed, ref) in _listed(run, agent_ids, "closed_refs").items() if ref in closed}


def working_ids(run: Path, agent_ids) -> set:
    """Of these agents, the ones with a turn or background work running now"""
    return {agent_id for agent_id, (states, ref) in _listed(run, agent_ids, "live_states").items() if states.get(ref)}


def idle_ids(run: Path, agent_ids) -> set:
    """Of these agents, the ones listed with no turn or background work running now (ended and closed ones too)"""
    return {agent_id for agent_id, (states, ref) in _listed(run, agent_ids, "live_states").items() if states.get(ref) is False}


def reset_waiting_ids(run: Path) -> set:
    """Agents stopped at a usage limit that the watcher wakes after the reset, closed sessions included"""
    from . import watcher  # it imports this module

    waiting = store.read_json(watcher.state_path(run), {}).get("waiting") or []
    return {entry.get("agent_id") for entry in waiting}


def told_to_rest_ids(run: Path) -> set:
    """Agents the lead told to rest until a time still ahead (watch --rest AGENT --until HH:MM)"""
    from . import watcher  # it imports this module

    until_by_agent = store.read_json(watcher.state_path(run), {}).get("rest_until") or {}
    return {agent_id for agent_id, until in until_by_agent.items() if not has_passed(until)}


def closed_owners(run: Path) -> list:
    """(task, agent id) of held tasks whose worker session is closed and resumable; the tasks stay with their workers
    (not those waiting for a limit reset, a lock or a wait job of their own, nor told to rest until later)
    """
    held = [task for task in ledger.list_tasks(run)
            if task["status"] in statuses.ACTIVE_STATUSES and task.get("agent_id") and not task.get("machine")]
    closed = closed_ids(run, {task["agent_id"] for task in held}) - reset_waiting_ids(run) - told_to_rest_ids(run)
    return [(task, task["agent_id"]) for task in held
            if task["agent_id"] in closed and not stops.is_stopped(run, task["id"], task["agent_id"])
            and not waiting_for(run, task["agent_id"])]


def closed_words(owners: list) -> str:
    """One text for every closed session found together (an app restart closes them all)"""
    listed = ", ".join(f"{task['id']} (agent {agent_id})" for task, agent_id in owners)
    return (f"{len(owners)} worker session(s) closed, resumable: {listed}. Resume: send a prompt to the same session. "
            "Another worker only if you decide so: orchestra_cli.py fail <task> --reason <why>, then dispatch <task>. "
            "Resting on purpose: orchestra_cli.py watch --rest <agent> --until HH:MM")


def tell_lost_locks(run: Path) -> None:
    """A lock passed on while its holder's session was closed: told once the session is back (a message would open it)"""
    from . import watcher  # it imports this module

    lost = computer_locks.lost_in(run.name)
    if not lost:
        return
    away = closed_ids(run, lost) | ended_ids(run, lost)
    for agent_id in set(lost) - away:
        agent = roster.agent_by_id(run, agent_id)
        if agent is not None:
            names = computer_locks.pop_lost(run.name, agent_id)
            if names:
                watcher._send(agent, lost_words(names))


def lost_words(names: list) -> str:
    return (f"Your lock {', '.join(names)} passed on while your session was closed. Do not go on using it: "
            f"orchestra_cli.py lock wait <name> first.")


def interrupt_ended_owners(run: Path) -> list:
    """Held tasks whose worker the app closed > interrupted with the resume record, one attempt counted
    > (task id, attempts) of the tasks changed by this call
    """
    held = [task for task in ledger.list_tasks(run)
            if task["status"] in statuses.ACTIVE_STATUSES and task.get("agent_id") and not task.get("machine")]
    ended = ended_ids(run, {task["agent_id"] for task in held})
    changed = []
    for task in held:
        if task["agent_id"] not in ended or stops.is_stopped(run, task["id"], task["agent_id"]):
            continue
        agent = roster.agent_by_id(run, task["agent_id"])
        outcome = ledger.mark_interrupted(run, task["id"], reaper.resume_record(task, agent), is_lost_worker=True)
        if isinstance(outcome, dict):
            changed.append((task["id"], outcome["attempts"]))
    return changed


def interrupted_words(task_id: str) -> str:
    return f"{task_id} interrupted (start another worker: orchestra_cli.py dispatch {task_id})"


def waiting_for(run: Path, agent_id: str) -> Optional[str]:
    """What a quiet worker waits for, and how long: a computer lock it queues for, else a wait job of its own; None"""
    queued = computer_locks.waiting_of(run.name, agent_id)
    if queued:
        name, since = queued[0]
        return f"waiting for lock {name} for {int((time.time() - since) // 60)} min"
    from . import wait_commands  # it imports worker_watch, which imports this module

    for path in sorted(wait_commands.jobs_folder(str(run)).glob(f"*{wait_commands.JOB_SUFFIX}")):
        record = store.read_json(path, {})
        if record.get("status") == "running" and record.get("owner_agent_id") == agent_id and _is_wait_alive(wait_commands, record):
            minutes = int((time.time() - record["started_at"]) // 60)
            return f"waiting for wait job {record.get('id')} for {minutes} min"
    return None


def _is_wait_alive(wait_commands, record: dict) -> bool:
    # Windows gives no process start time here, so a running record is taken at its word
    return os.name == "nt" or wait_commands._is_process_alive(record)
