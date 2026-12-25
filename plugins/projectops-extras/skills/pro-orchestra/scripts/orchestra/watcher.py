"""One small process for all open runs, no model: it notices that a lead or a worker is near or at its usage limit

It never needs the stopped session's turn: it reads the usage and the transcript, then tells, wakes, or waits for the
reset. One per PROJECTOPS_HOME, started by the first run and ending with the last; any status or lead check starts it
again when it died.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from . import (accounts, anomalies, app_state, statuses, worker_watch, build_outputs, machine, task_clock, config, detached, handoff, inbox, lead_relay, ledger, limit_signals, project, roster, run_lookup, start_records, succession, usage,
               runtimes, seat, self_upgrade, stops, store, successor, successor_claim, early_handover, handoff_points)
from .defaults import LEAD_ROLE_NAME
from .projectops_paths import HOME_FOLDER_NAME, projectops_home

STATE_FILE_NAME = "watcher.json"
TICK_SECONDS = 120
# A run nothing changed in for this long has no watcher left, unless it waits for a reset
IDLE_END_SECONDS = 24 * 3600
WARN_PERCENT = 80
WARN_MINUTES_LEFT = 30
WORKER_RESUME_TEXT = "The usage limit has reset. Continue your task from your save point and report."
ON_LIMIT_WAIT = "wait"
ON_LIMIT_TELL = "tell"
ON_LIMIT_SUCCESSOR = "successor"
# Sessions the watcher may start by itself in a day; after that it only tells
DISK_RECOVERED_FACTOR = 1.2
# At most one worker is woken in this time: each wake grows memory, swap and disk use
WAKE_GAP_SECONDS = 120
DISK_LISTED = 5
STARTS_PER_DAY = 4
# A worker is waited for instead of replaced when its limit resets within this
WAIT_INSTEAD_SECONDS = 3 * 60 * 60
NOTIFY_TIMEOUT_SECONDS = 10
# A toast through Windows PowerShell 5.1, which every Windows ships with, sent under its own app id (nothing to register).
# The script is constant: the text arrives in an environment variable and becomes a text node, so it is never code
NOTIFY_TEXT_ENV = "PROJECTOPS_NOTIFY_TEXT"
WINDOWS_TOAST_SCRIPT = "; ".join((
    "$ErrorActionPreference = 'Stop'",
    "[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]",
    "$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent('ToastText02')",
    "$lines = $xml.GetElementsByTagName('text')",
    "[void]$lines.Item(0).AppendChild($xml.CreateTextNode('projectops'))",
    f"[void]$lines.Item(1).AppendChild($xml.CreateTextNode($env:{NOTIFY_TEXT_ENV}))",
    "$notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
    "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe')",
    # Switched off, Show() would succeed and nothing would appear. Windows has no setting to report for an app that never
    # sent a toast (the value is empty then), so the switch for all notifications is read on its own
    "$all = Get-ItemProperty -ErrorAction SilentlyContinue 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\PushNotifications'",
    "if ($all.ToastEnabled -eq 0 -or ($notifier.Setting -and $notifier.Setting -ne 'Enabled')) { exit 1 }",
    "$notifier.Show([Windows.UI.Notifications.ToastNotification]::new($xml))",
))


def state_path(run: Path) -> Path:
    """What the watcher remembers about one run: what it said, who waits for a reset, whether it is switched"""
    return Path(run) / STATE_FILE_NAME


def process_path() -> Path:
    """The one watcher of this PROJECTOPS_HOME: its pid and start time, and the sessions it started"""
    return store.work_dir(store.SKILL_FOLDER_NAME) / STATE_FILE_NAME


def is_alive(state: dict) -> bool:
    pid = state.get("pid")
    return bool(pid) and detached.process_start(pid) == state.get("pid_started_at")


def effective_of(run: Path):
    return accounts.apply(config.load(project.detect(store.root_of(run) or run)), run)


def is_watched(run: Path, effective=None) -> bool:
    """Open, not stopped and not switched off; a home other than the user's own is watched only when asked (--on)"""
    state = store.read_json(state_path(run), {})
    if state.get("is_off") or store.closed_at_of(run) is not None or stops.is_stopped(run):
        return False
    if state.get("is_on"):
        return True
    return projectops_home() == Path.home() / HOME_FOLDER_NAME and (effective or effective_of(run)).get("lead.watch") != "off"


def readiness_problems(run, effective) -> list:
    """Why the lead would not be passed on by itself; run None asks about the settings alone"""
    is_successor = effective.get("lead.on_limit") == ON_LIMIT_SUCCESSOR
    problems = []
    if run is not None and not is_watched(Path(run), effective):
        state = store.read_json(state_path(run), {})
        why = "it was switched off (watch --off)" if state.get("is_off") else (
            "lead.watch is off" if effective.get("lead.watch") == "off" else "this PROJECTOPS_HOME is watched only after watch --on")
        problems.append(f"this run is not watched: {why}")
    elif run is None and effective.get("lead.watch") == "off":
        problems.append("lead.watch is off")
    if is_successor and runtimes.starting_from_outside() is None:
        problems.append("lead.on_limit is successor, but no app here can open a session from outside")
    if is_successor and run is not None:
        holder = seat.holder_entry(Path(run))
        lead = roster.agent_by_id(Path(run), holder["agent_id"]) if holder else None
        if lead is not None and not lead.profile:
            problems.append("the lead's account is not known, so its handoff point cannot be seen (lead take --profile <alias>)")
    return problems


def _is_idle(run: Path) -> bool:
    """Nothing changed for a long time and nobody waits for a reset"""
    if store.read_json(state_path(run), {}).get("waiting"):
        return False
    changed = max((path.stat().st_mtime for path in run.glob("*.json") if path.name != STATE_FILE_NAME), default=0)
    return time.time() - changed > IDLE_END_SECONDS


def _watched_runs() -> list:
    found = []
    for run in (record.path for record in run_lookup.open_runs()):
        try:
            if is_watched(run) and not _is_idle(run):
                found.append(run)
        except (store.StoreError, OSError, ValueError):
            continue
    return found


def ensure_started(run: Path, effective) -> bool:
    """Make sure the watcher runs when this run is watched; True when it is watched"""
    if not is_watched(Path(run), effective):
        return False
    path = process_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with store.locked(path):
        state = store.read_json(path, {})
        # A watcher of an older version is replaced; it ends itself once it sees another pid in the file
        if not is_alive(state) or _is_newer_than(__file__, state.get("code")):
            pid = detached.start_cli(["watch", "--loop"])
            store.write_json(path, {**state, "pid": pid, "pid_started_at": detached.process_start(pid), "code": __file__}, 0o600)
    return True


def _is_newer_than(own: str, running: Optional[str]) -> bool:
    """A different copy takes over only when its plugin version is higher, or the running copy is gone
    An older install or a stale checkout would bring fixed alerts back. A copy without a readable version does take over
    """
    if running == own:
        return False
    if not running or not Path(running).is_file():
        return True
    own_version, running_version = self_upgrade.plugin_version(own), self_upgrade.plugin_version(running)
    return own_version is None or running_version is None or own_version > running_version


def running_versions(run: Path) -> dict:
    """{computer: version of the watch loop or None, run: versions of this run's watchers}"""
    state = store.read_json(process_path(), {})
    return {"computer": self_upgrade.version_text(state.get("code")) if is_alive(state) else None,
            "run": [self_upgrade.version_text(cli) for _, cli, watched in self_upgrade.run_watchers()
                    if watched == Path(run).name]}


def _change_state(path: Path, change) -> None:
    with store.locked(path):
        state = store.read_json(path, {})
        change(state)
        store.write_json(path, state, 0o600)


def loop() -> None:
    """Look at every watched run, then sleep; ends with the last one"""
    path = process_path()
    while True:
        # The home was removed (a temporary one): end without creating it again
        if not path.parent.is_dir():
            return
        moved_to = self_upgrade.switch(["watch", "--loop"])
        if moved_to:
            _change_state(path, lambda state: state.update(pid=moved_to, pid_started_at=detached.process_start(moved_to)))
            return
        # Read and left under the lock: a starter has written our pid, and a run that starts now is seen or starts anew
        with store.locked(path):
            state = store.read_json(path, {})
            # Another watcher took the file over
            if state.get("pid") not in (None, os.getpid()):
                return
            # After a switch the same process runs other code
            if state.get("pid") == os.getpid() and state.get("code") != __file__:
                store.write_json(path, {**state, "code": __file__}, 0o600)
                state["code"] = __file__
            runs = _watched_runs()
            if not runs:
                store.write_json(path, {**state, "pid": None}, 0o600)
                return
        for run in runs:
            try:
                if self_upgrade.end_older_run_watchers(run.name):
                    detached.start_cli(["wait", "--run-watch", "--run", run.name])
                tick(run)
            except (store.StoreError, store.LockTimeoutError, OSError, ValueError) as error:
                failed = type(error).__name__
                _change_state(state_path(run), lambda saved: saved.update(last_error=failed))
        time.sleep(TICK_SECONDS)


# One look

def tick(run: Path) -> list:
    """Check the lead and every busy worker once > act; returns what was done"""
    root = store.root_of(run)
    effective = effective_of(run)
    handoff.renew_if_changed(run)
    read = limit_signals.reading()
    done: list = []
    holder = seat.holder_entry(run)
    lead = roster.agent_by_id(run, holder["agent_id"]) if holder else None
    on_limit = effective.get("lead.on_limit")

    stopped: list = []
    resumed: list = []                  # at most one worker woken by discovery per look, like the waiting list
    is_lead_stopped = False

    def at_limit(agent, who, verdict, task=None):
        return _at_limit(run, agent, who, verdict, on_limit, effective, root, task, stopped)

    if lead is not None:
        verdict = limit_signals.check(run, lead, root, read)
        if verdict.state == "limited":
            is_lead_stopped = True
            done += at_limit(lead, LEAD_ROLE_NAME, verdict)
        elif verdict.state == "unproven":
            done += _say_unproven(run, lead, LEAD_ROLE_NAME, verdict)
        else:
            _change_state(state_path(run), lambda state: state.update(stopped_why=None))
            done += _hand_over(run, lead, read, on_limit, effective, root) or (
                [] if successor_claim.pending(run) else _near_limit(run, lead, read, effective))
    done += _say_ended_owners(run)
    for task in ledger.list_tasks(run):
        if task.get("status") not in ledger.HELD_STATUSES or not task.get("agent_id") or task.get("machine"):
            continue
        worker = roster.agent_by_id(run, task["agent_id"])
        runtime = runtimes.get(worker.runtime or "") if worker else None
        # An in-process worker shares the lead's account and session
        if runtime is None or not runtime.is_separate_session or stops.is_stopped(run, task["id"], worker.agent_id):
            continue
        verdict = limit_signals.check(run, worker, root, read)
        # Stopped by the limit earlier and never registered (older watcher, restart): found from its transcript
        if on_limit != ON_LIMIT_TELL and not resumed and verdict.state == "working":
            resumed = _wake_unregistered(run, task["id"], worker, root, verdict, effective)
        if verdict.state == "limited":
            done += at_limit(worker, task["id"], verdict, task)
        elif verdict.state == "unproven":
            done += _say_unproven(run, worker, task["id"], verdict)
    done += _say_stopped_workers(run, stopped, is_lead_stopped)
    done += _say_disk_low(run, root, effective)
    done += say_all_over_limit(run)
    done += _give_next_task(run, root, read)
    return done + resumed + _wake_after_reset(run, read, root, effective)


def _give_next_task(run: Path, root, read: dict) -> list:
    """`watch --auto-next on`: an idle worker takes the next ready task; the lead is told"""
    from . import auto_next  # dispatch imports this module

    done: list = []
    setting = store.read_json(state_path(run), {}).get("auto_next")
    for agent, task_id, message in auto_next.give(run, root, setting, read):
        if _send(agent, message):
            done += _say_once(run, f"auto_next:{task_id}", f"{task_id} was given to the idle worker {agent.agent_id} "
                              "(auto next). Nothing to do unless you meant it for someone else.")
        else:
            ledger.mark_interrupted(run, task_id, {})
            done += _say_once(run, f"auto_next_failed:{task_id}", f"{task_id} could not be sent to {agent.agent_id}; "
                              f"it is interrupted. Start a worker: orchestra_cli.py dispatch {task_id}")
    return done


def _say_ended_owners(run: Path) -> list:
    """Tasks whose worker the app closed are interrupted and the lead is told once, with the command"""
    said: list = []
    for task_id, attempts in app_state.interrupt_ended_owners(run):
        said += _say_once(run, f"owner_ended:{task_id}:{attempts}",
                          f"worker closed in the app: {app_state.interrupted_words(task_id)}")
        # The per-run worker watcher would tell the same event again
        worker_watch.mark_told(run, [(task_id, f"{statuses.STATUS_INTERRUPTED}:{attempts}", "")])
    app_state.tell_lost_locks(run)
    return said + _say_closed_owners(run)


def _say_closed_owners(run: Path) -> list:
    """Closed but resumable sessions: one message for those not told yet
    Told again only after progress (a heartbeat, a new attempt): the app closes an idle session again and again
    """
    owners = app_state.closed_owners(run)
    keys = {_closed_key(task): (task, agent_id) for task, agent_id in owners}
    told = store.read_json(state_path(run), {}).get("said", [])
    new_keys = [key for key in keys if key not in told]
    # Marks of tasks that moved on or were handed in are dropped; a session merely seen open keeps its mark
    held = {_closed_key(task) for task in ledger.list_tasks(run) if task["status"] in statuses.ACTIVE_STATUSES}
    _change_state(state_path(run), lambda state: state.update(
        said=[key for key in state.get("said", []) if not key.startswith("owner_closed:") or key in held]))
    if not new_keys:
        return []
    said = _say_once(run, new_keys[0], app_state.closed_words([keys[key] for key in new_keys]))
    _change_state(state_path(run), lambda state: state.setdefault("said", []).extend(new_keys[1:]))
    worker_watch.mark_told(run, [(keys[key][0]["id"], f"closed:{keys[key][0].get('attempts', 0)}", "") for key in new_keys])
    return said


def _closed_key(task: dict) -> str:
    return f"owner_closed:{task['id']}:{task.get('attempts', 0)}:{task.get('last_seen') or ''}"


def _say_disk_low(run: Path, root, effective) -> list:
    """One message per computer while the disk stays low, with what this run can give back and the command"""
    minimum = effective.get("machine.min_free_disk_gb")
    free = machine.free_disk_gb(root or run)
    if not isinstance(minimum, (int, float)) or minimum <= 0 or free is None:
        return []
    is_told = store.read_json(process_path(), {}).get("disk_low", False)
    # Told again only after it recovered with some margin, so a disk around the limit is not repeated
    if free >= minimum * DISK_RECOVERED_FACTOR and is_told:
        _change_state(process_path(), lambda state: state.pop("disk_low", None))
    if free >= minimum or is_told:
        return []
    _change_state(process_path(), lambda state: state.update(disk_low=True))
    entries = build_outputs.removable(run)
    listed = ", ".join(f"{entry['path']} ({entry['bytes'] / 1024 ** 3:.1f} GB, {entry['task_id']})" for entry in entries[:DISK_LISTED])
    action = (f"Removable build output of verified tasks: {listed}. Run `orchestra_cli.py clean-builds --run {run.name} --apply`."
              if entries else "No build output of a verified task of this run to remove.")
    return _say_once(run, f"disk:{time.time()}", f"disk low: {free:.1f} GB free, limit {minimum:g} GB. {action}")


def say_all_over_limit(run: Path) -> list:
    """Also asked by lead check and lead inbox, so the lead sees it without waiting for the next tick"""
    return [line for task in ledger.list_tasks(run) for line in say_over_limit(run, task)]


def say_over_limit(run: Path, task: dict) -> list:
    """One line to the lead when a task has used up its minutes, once per limit; no worker is stopped here"""
    if task.get("status") not in ledger.ACTIVE_STATUSES or not task_clock.is_over(task):
        return []
    ledger.mark_over_limit(run, task["id"])
    text = (f"{task['id']} is over its {task['minutes']:g} minutes. Choose: go on (extend {task['id']} --minutes M), cut the scope (return), "
            f"split (split {task['id']} --tasks-file F) or stop (stop {task['id']}).")
    return _say_once(run, f"minutes:{task['id']}:{task['minutes']:g}", text)


def _handoff_at(effective, alias: str, read: dict) -> float:
    provider, plan = read.get("plans", {}).get(alias, (None, None))
    return handoff_points.point_of(effective, alias, provider, plan)[0]


def _hand_over(run: Path, lead, read: dict, on_limit: str, effective, root) -> list:
    """At the handoff point with on_limit successor, start the successor now instead of asking the lead to"""
    if on_limit != ON_LIMIT_SUCCESSOR:
        return []
    window = next((item for item in read["profiles"].get(lead.profile or "", [])
                   if item["name"] == usage.FIVE_HOUR_WINDOW_NAME), None)
    if window is None or successor_claim.pending(run) or _is_capped() or not handoff_points.is_due(
            effective, window["percent"], window["minutes_left"], _handoff_at(effective, lead.profile, read)):
        return []
    outcome = early_handover.start(run, root, effective, lead)
    if outcome is None:
        return []
    alias, agent_id, problem = outcome
    if agent_id is None:
        # No mark per window: it is tried again at the next look
        return _say_once(run, f"early_failed:{_event_of(window)}",
                         f"usage handover: {lead.profile} five_hour at {window['percent']:g}%, no successor yet: {problem}.")
    text = (f"usage handover: {lead.profile} five_hour at {window['percent']:g}%. A successor was started on {alias} "
            f"(agent {agent_id}). Start no other; stop leading once it runs lead take.")
    notify(f"projectops run {run.name}: the lead passes to {alias}.")
    return _say_once(run, f"early:{agent_id}", text)


def _is_capped() -> bool:
    return start_records.count() >= STARTS_PER_DAY


def _near_limit(run: Path, lead, read: dict, effective) -> list:
    """Say it once per window: at the warning line, and again at the handover line"""
    window = limit_signals.fullest(read["profiles"].get(lead.profile or "", []))
    # Full: no room left to hand over, and a message would only start a turn that fails; the proof decides
    if window is None or window["percent"] >= limit_signals.FULL_PERCENT:
        return []
    left = window["minutes_left"]
    if handoff_points.is_due(effective, window["percent"], left, _handoff_at(effective, lead.profile or "", read)):
        line, order = "handover", f"Run `lead check --run {run.name}` now and hand over while there is room."
    elif window["percent"] >= WARN_PERCENT or (left is not None and left <= WARN_MINUTES_LEFT):
        line, order = "warning", "Start no new worker on this account and bring workers that can wait to a save point."
    else:
        return []
    speed = "" if left is None else f", full in about {left:.0f} min at this speed"
    text = f"usage {line}: {lead.profile} {window['name']} at {window['percent']:g}%{speed}. {order}"
    return _say_once(run, f"{line}:{lead.profile}:{_event_of(window)}", text)


def _start_successor(run: Path, root, effective, agent, who: str, task) -> tuple:
    """(what was done, on_limit to fall back to) with the daily cap on sessions started without a person"""
    if _is_capped():
        # The cap counts new sessions; waking the stopped one after the reset starts none
        return f"No successor: {STARTS_PER_DAY} were already started today.", ON_LIMIT_WAIT
    agent_id, alias, problem = successor.start(run, root, effective, agent, who, task)
    if agent_id is None:
        # Without room or an app, waiting for the reset is what is left
        return f"No successor: {problem}.", ON_LIMIT_WAIT
    return f"A successor was started on {alias} (agent {agent_id}).", None


def _lock_commands():
    from . import lock_commands  # it imports this module
    return lock_commands


def _at_limit(run: Path, agent, who: str, verdict, on_limit: str, effective, root, task, stopped: list = None) -> list:
    """Once per agent and window: tell, then start a successor or remember to wake it after the reset, as on_limit says"""
    key = f"limit:{who}:{_event_of(verdict.window)}"
    if key in store.read_json(state_path(run), {}).get("said", []):
        return []
    # A successor already on its way: nothing is marked, so this is looked at again if it never arrives
    if who == LEAD_ROLE_NAME and successor_claim.pending(run):
        return []
    reset = verdict.window["resets_at"]
    when = "an unknown time" if reset is None else time.strftime("%m-%d %H:%M", time.localtime(reset))
    who_text = "the lead" if who == LEAD_ROLE_NAME else f"the worker of {who}"
    started_text = ""
    # A worker whose account frees up soon is woken as it is, which keeps its model, context and settings
    if on_limit == ON_LIMIT_SUCCESSOR and task is not None and reset is not None and reset - time.time() <= WAIT_INSTEAD_SECONDS:
        on_limit = ON_LIMIT_WAIT
    if on_limit == ON_LIMIT_SUCCESSOR:
        started_text, on_limit = _start_successor(run, root, effective, agent, who, task)
    if task is not None:
        # With tell nobody wakes the worker: the task is freed here so a lead can hand it out again after the reset
        if on_limit == ON_LIMIT_TELL:
            ledger.mark_interrupted(run, task["id"], {"transcript": agent.transcript, "worktree": agent.worktree})
        ledger.mark_limit_stop(run, task["id"], agent.profile, reset)
        _lock_commands().release_stopped(run, run.name, agent.agent_id)
    plan = f"It is woken after the reset at {when}." if on_limit == ON_LIMIT_WAIT else "" if on_limit is None else (
        f"Reset at {when}. In any other session of this project say: take over as lead (orchestra_cli.py lead take --force --run {run.name})."
        if who == LEAD_ROLE_NAME else f"Reset at {when}. Its task keeps its save point, branch and worktree; after the reset run reap, it names the dispatch.")
    plan = " ".join(part for part in (started_text, plan) if part)
    text = f"usage limit: {who_text} ({agent.profile}) stopped, proof {verdict.proof}. {plan}"
    _change_state(state_path(run), lambda state: state.update(stopped_why=text if who == LEAD_ROLE_NAME and on_limit else None))
    if on_limit == ON_LIMIT_WAIT:
        entry = {"who": who, "agent_id": agent.agent_id, "profile": agent.profile, "window": verdict.window["name"]}
        # A cap stop with no error or refusal line: a transcript that grew later shows somebody woke it
        transcript = limit_signals.transcript_of(agent, root) if verdict.proof == "C" else None
        if transcript and not runtimes.limit_in_transcript(transcript):
            entry["stopped_mtime"] = transcript.stat().st_mtime
        _change_state(state_path(run), lambda state: state.setdefault("waiting", []).append(entry))
    if who != LEAD_ROLE_NAME and stopped is not None:
        stopped.append({"key": key, "task_id": who, "profile": agent.profile, "when": when, "proof": verdict.proof,
                        "started": started_text, "on_limit": on_limit})
        return []
    done = _say_once(run, key, text, is_lead_stopped=who == LEAD_ROLE_NAME)
    if who == LEAD_ROLE_NAME:
        notify(f"projectops run {run.name}: the lead hit its usage limit. {plan}")
    return done


def _say_stopped_workers(run: Path, stopped: list, is_lead_stopped: bool) -> list:
    """One message per account and reset for all workers stopped at this look"""
    groups: dict = {}
    for entry in stopped:
        groups.setdefault((entry["profile"], entry["when"]), []).append(entry)
    done: list = []
    for (profile, when), entries in groups.items():
        if len(entries) == 1:
            key, task_ids = entries[0]["key"], entries[0]["task_id"]
        else:
            task_ids = ", ".join(entry["task_id"] for entry in entries)
            key = f"limit:{profile}:{when}:{task_ids}"
        started = " ".join(f"{entry['task_id']}: {entry['started']}" for entry in entries if entry["started"])
        next_step = {ON_LIMIT_WAIT: f"They are woken after the reset at {when}.",
                     ON_LIMIT_TELL: f"Reset at {when}. Their save points stay; after the reset run reap, it names the dispatches."
                     }.get(entries[0]["on_limit"], f"Reset at {when}.")
        text = (f"usage limit: {profile} stopped {len(entries)} worker(s): {task_ids}. Proof {entries[0]['proof']}. "
                f"{' '.join(part for part in (started, next_step) if part)}")
        done += _say_once(run, key, text, is_lead_stopped=is_lead_stopped)
        # Marked per worker too, so the next look does not say it again
        _change_state(state_path(run), lambda state: state.setdefault("said", []).extend(
            entry["key"] for entry in entries if entry["key"] != key))
    return done


def _say_unproven(run: Path, agent, who: str, verdict) -> list:
    """A full window and a silent session whose transcript cannot be read: tell only, nothing is started or woken"""
    who_text = "the lead" if who == LEAD_ROLE_NAME else f"the worker of {who}"
    text = (f"usage limit, not proven: {agent.profile} is full and {who_text} is not running, but its transcript cannot "
            "be read. Look at that session; nothing was started.")
    done = _say_once(run, f"unproven:{who}:{_event_of(verdict.window)}", text, is_lead_stopped=who == LEAD_ROLE_NAME)
    if done and who == LEAD_ROLE_NAME:
        notify(f"projectops run {run.name}: {text}")
    return done


def _wake_after_reset(run: Path, read: dict, root, effective) -> list:
    """One stopped agent per tick, the lead first, and only when a fresh reading shows room again (a stopped lead may be relayed first)"""
    waiting = store.read_json(state_path(run), {}).get("waiting") or []
    for entry in sorted(waiting, key=lambda item: item["who"] != LEAD_ROLE_NAME):
        if entry["who"] == LEAD_ROLE_NAME:
            # The seat moved on while it waited: nothing left for it to continue
            holder = seat.holder_entry(run)
            if holder and holder["agent_id"] != entry["agent_id"]:
                _change_state(state_path(run), lambda state: state.update(waiting=[item for item in state.get("waiting", []) if item != entry]))
                continue
            relayed = _relay_lead(run, entry, effective, read)
            if relayed:
                return relayed
        windows = read["profiles"].get(entry["profile"], [])
        window = next((item for item in windows if item["name"] == entry["window"]), None)
        if window is None or window["percent"] >= limit_signals.FULL_PERCENT or not limit_signals.is_account_free(entry["profile"]):
            continue
        agent = roster.agent_by_id(run, entry["agent_id"])
        transcript = None if agent is None else limit_signals.transcript_of(agent, store.root_of(run))
        # A new turn after the stop: the lead or the user woke it already
        if transcript and _took_a_turn(transcript, entry):
            _change_state(state_path(run), lambda state: state.update(waiting=[item for item in state.get("waiting", []) if item != entry]))
            continue
        is_worker = entry["who"] != LEAD_ROLE_NAME
        if is_worker:
            may_wake, told = _wake_gate(run, root, effective)
            if not may_wake:
                return told                 # the entry stays: looked at again next time
            _change_state(state_path(run), lambda state: state.update(woke_at=time.time()))
        if transcript:
            _mark_said(run, _resume_key(entry["agent_id"], transcript))
        text = (f"The usage limit has reset. Continue where you stopped: run `lead check --run {run.name}`, then `lead inbox --run {run.name}`."
                if entry["who"] == LEAD_ROLE_NAME else
                WORKER_RESUME_TEXT)
        if agent is None or not _send(agent, text):
            notify(f"projectops run {run.name}: the limit has reset, but {entry['who']} could not be woken.")
        _change_state(state_path(run), lambda state: state.update(waiting=[item for item in state.get("waiting", []) if item != entry]))
        return [f"woke {entry['who']}"]
    return []


def _relay_lead(run: Path, entry: dict, effective, read: dict) -> list:
    """The stopped lead waits for a late reset while an earlier lead's account has room > ask that one to take over"""
    if limit_signals.is_account_free(entry["profile"]):
        return []
    for agent in lead_relay.candidates(run, entry["agent_id"], effective, read):
        if not _send(agent, lead_relay.take_over_text(run.name, entry["profile"])):
            continue
        _change_state(state_path(run), lambda state: state.update(
            stopped_why=None, waiting=[item for item in state.get("waiting", []) if item != entry]))
        notify(f"projectops run {run.name}: the lead passes back to {agent.profile}.")
        return _say_once(run, f"relay:{agent.agent_id}:{entry['agent_id']}",
                         f"usage handover: the lead on {entry['profile']} is stopped; the earlier lead {agent.agent_id} "
                         f"on {agent.profile} was asked to take over.", is_lead_stopped=True)
    return []


def _took_a_turn(transcript: Path, entry: dict) -> bool:
    """The session went on after it stopped: its transcript grew (cap stop) or no longer ends at the limit error"""
    stopped_mtime = entry.get("stopped_mtime")
    if stopped_mtime is not None:
        return transcript.stat().st_mtime > stopped_mtime
    return not runtimes.limit_in_transcript(transcript)


def _wake_gate(run: Path, root, effective) -> tuple:
    """(may one worker be woken now, what to tell the lead): no while the disk is low or one was just woken"""
    minimum = effective.get("machine.min_free_disk_gb_to_wake")
    free = machine.free_disk_gb(root or run)
    state = store.read_json(state_path(run), {})
    if isinstance(minimum, (int, float)) and minimum > 0 and free is not None and free < minimum:
        if state.get("is_wake_held"):
            return False, []
        _change_state(state_path(run), lambda saved: saved.update(is_wake_held=True))
        return False, _say_once(run, f"wake_held:{time.time()}", f"limit-stopped workers are not woken: {free:.1f} GB free, "
                                f"needs {minimum:g} GB (machine.min_free_disk_gb_to_wake). Free disk space; it is tried again.")
    if state.get("is_wake_held"):
        _change_state(state_path(run), lambda saved: saved.pop("is_wake_held", None))
    return time.time() - state.get("woke_at", 0) >= WAKE_GAP_SECONDS, []


def _wake_unregistered(run: Path, task_id: str, worker, root, verdict, effective) -> list:
    """A held task whose closed session ends at a usage-limit error although its account has room again"""
    if verdict.window is None or verdict.window["percent"] >= limit_signals.FULL_PERCENT:
        return []
    transcript = limit_signals.transcript_of(worker, root)
    if not transcript or not runtimes.limit_in_transcript(transcript) or not limit_signals.is_account_free(worker.profile):
        return []
    key = _resume_key(worker.agent_id, transcript)
    if key in store.read_json(state_path(run), {}).get("said", []) or not limit_signals.is_stopped_running(worker):
        return []
    may_wake, told = _wake_gate(run, root, effective)
    if not may_wake:
        return told
    _mark_said(run, key)
    _change_state(state_path(run), lambda state: state.update(woke_at=time.time()))
    if not _send(worker, WORKER_RESUME_TEXT):
        notify(f"projectops run {run.name}: the limit has reset, but {task_id} could not be woken.")
        return []
    return [f"woke {task_id}"]


def _resume_key(agent_id: str, transcript: Path) -> str:
    """One wake per limit stop: the file stands still until the session takes its next turn"""
    return f"resume:{agent_id}:{int(transcript.stat().st_mtime)}"


def _mark_said(run: Path, key: str) -> None:
    _change_state(state_path(run), lambda state: state.setdefault("said", []).append(key))


# Saying it

def _event_of(window: dict) -> str:
    """The same window period: its name and reset time, to the nearest hour"""
    reset = window["resets_at"]
    return f"{window['name']}:{'?' if reset is None else round(reset / 3600)}"


def _say_once(run: Path, key: str, text: str, is_lead_stopped: bool = False) -> list:
    """Into the inbox (kept for whoever leads next) and, when the lead can read it, to the lead"""
    if key in store.read_json(state_path(run), {}).get("said", []):
        return []
    try:
        text = anomalies.seen(run, key, text)
    except Exception as error:  # noqa: BLE001 - the record is extra: the message goes out without it
        failed = type(error).__name__
        _change_state(state_path(run), lambda state: state.update(last_error=failed))
    if not inbox.text_refusal(text):
        inbox.add(run, "watcher", "report", None, text)
    # Marked only once it is in the inbox: a message that failed on the way is said at the next look
    _mark_said(run, key)
    holder = seat.holder_entry(run)
    if not is_lead_stopped and holder:
        lead = roster.agent_by_id(run, holder["agent_id"])
        if lead is not None:
            _send(lead, text)
    return [text]


def _send(agent, text: str) -> bool:
    command = runtimes.wake_command(agent.runtime, agent.runtime_ref or agent.agent_id, text) if agent.runtime else None
    if command is None:
        return False
    try:
        return subprocess.run(command, capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def notify(text: str) -> bool:
    """A system notification, for when no session can tell the user; the text is passed as data, never as script"""
    options = {}
    if sys.platform == "darwin":
        command = ["osascript", "-e", "on run argv", "-e", 'display notification (item 1 of argv) with title "projectops"',
                   "-e", "end run", text]
    elif sys.platform == "win32":
        # The full path: a powershell.exe lying in the working folder must not be picked up
        powershell = Path(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
        command = [str(powershell), "-NoProfile", "-NonInteractive", "-Command", WINDOWS_TOAST_SCRIPT]
        options = {"env": {**os.environ, NOTIFY_TEXT_ENV: text}, "creationflags": subprocess.CREATE_NO_WINDOW}
    elif shutil.which("notify-send"):
        command = ["notify-send", "projectops", text]
    else:
        return False
    try:
        return subprocess.run(command, capture_output=True, timeout=NOTIFY_TIMEOUT_SECONDS, **options).returncode == 0
    # ValueError: a text no environment variable can hold (a NUL)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False
