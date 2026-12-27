"""PreToolUse hook (Agent, session-opening MCP tools, Bash): pro-orchestra lineage, the worker depth rule, the lead's
no-waiting rule and no killing of shared tools by name; after a Bash call: note a slow foreground call of the lead; at session start: say when a run stands still
Silent unless the project has a current run and the calling session is bound in its roster (any failure is silent too)
A replaced lead may neither open a session nor send to the run's agents
Then: a call that opens an agent session (any runtime's is_spawn_call) from a worker is denied; Agent from a worker and
background Bash are recorded as its children
The matcher in hooks.json lists the tools: a runtime that opens sessions through a new MCP tool adds it there
Input: Claude Code and Codex call it from hooks.json; omp through hooks/pre/orchestra_lineage.ts (same JSON)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import sys
import time
import uuid
from pathlib import Path

HOOKS_FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS_FOLDER))

AGENT_TOOL = "Agent"
BASH_TOOL = "Bash"
# Same names as orchestra.store: the first check runs before the package is imported
SKILL_FOLDER_NAME = "orchestra"
CURRENT_FILE_NAME = "current.json"
# Role of the agent that may open agent sessions (orchestra.defaults.LEAD_ROLE_NAME)
LEAD_ROLE_NAME = "lead"
# Seconds to wait for the roster lock: the hook budget is 5 seconds, and a busy roster is skipped, not waited for
LOCK_TIMEOUT_SECONDS = 1
AFTER_CALL_EVENTS = ("PostToolUse", "PostToolUseFailure")
# A call shorter than this is never worth looking the run up for
SHORTEST_SLOW_CALL_SECONDS = 1
SLOW_CALLS_FILE_NAME = "slow_calls.jsonl"
# One marker per run and session: the direct-send hint is said once
SEND_HINT_FOLDER_NAME = "send-hints"
# Longest label of a registered child (the start of the Agent description or of the background command)
LABEL_MAX_CHARACTERS = 120
SKILL_SCRIPTS_FOLDER = ("skills", "pro-orchestra", "scripts")
SKILL_PACKAGE_NAME = "orchestra"
TOOL_COPY_FOLDER_NAME = "pro-orchestra"
# What a stopped worker may still run: one orchestra report or fail, or one git command that only saves
SAVE_OR_REPORT_PATTERN = re.compile(r"^[^;&|\n`$]*(?:orchestra(?:_cli\.py)?['\"]?\s+(?:report|fail)\b|git\s+(?:status|diff|add|commit)\b)[^;&|\n`$]*$")

# Killing by name: the programs, and what of the computer's shared tools they must not be aimed at by any session of a run
KILL_BY_NAME_PROGRAMS = ("pkill", "killall")
SHARED_PROCESS_PATTERN = re.compile(r"gradle|kotlin|java\b|xcodebuild|xctest|flutter|\bdart|maestro|\badb\b|emulator|qemu|simulator|simctl"
                                    r"|chrom|safari|firefox|msedge|playwright|webdriver|\bnode\b|\bnpm\b|\bvite\b|\bmetro\b", re.IGNORECASE)
# Words that may stand before the program of a simple command
COMMAND_PREFIXES = ("sudo", "nohup", "command", "exec", "time", "env", "xargs", "timeout", "nice", "setsid", "then", "do",
                    "else", "if", "while", "!", "{")
SHELLS = ("sh", "bash", "zsh")


def main(stdin_text: str) -> int:
    try:
        response = build_response(json.loads(stdin_text or "{}"))
    except Exception:  # noqa: BLE001 - a hook bug must not block the user's work
        return 0
    if response:
        print(json.dumps(response))
    return 0


def build_response(payload: dict) -> dict | None:
    """One hook input > deny answer, or None (nothing to say; a child may have been registered on the way)"""
    tool_name = payload.get("tool_name")
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    session_id = str(payload.get("session_id") or "").strip()
    event = payload.get("hook_event_name")
    if event == "SessionStart":
        return note_stopped_run(payload)
    if event in AFTER_CALL_EVENTS:
        return note_slow_call(event, payload, tool_name, tool_input, session_id)
    # Cheap exits first: this runs on every Bash call (a foreground command can still open a session in a CLI runtime)
    if not isinstance(tool_name, str) or not session_id or not has_any_current_run():
        return None
    scripts = find_skill_scripts()
    if scripts is None:
        return None
    sys.path.insert(0, str(scripts))
    from orchestra import hook_marks, project, runtimes, wait_guard  # noqa: E402 - path set above

    # The proof lead take looks for that this session's hooks run (Codex: only once trusted)
    if tool_name == BASH_TOOL and "lead take" in str(tool_input.get("command") or ""):
        hook_marks.note(session_id)

    is_session_spawn = runtimes.is_session_spawn(tool_name, tool_input)
    send_target = runtimes.send_target(tool_name, tool_input)
    is_background_job = tool_name == BASH_TOOL and tool_input.get("run_in_background") is True
    # Cheap text check first: only a command that could keep a lead busy needs the run looked up
    may_keep_busy = wait_guard.may_block(tool_name, tool_input)
    is_name_kill = tool_name == BASH_TOOL and kills_shared_by_name(str(tool_input.get("command") or ""))
    has_stop_flag = has_any_stop_flag()
    if not (is_name_kill or has_stop_flag or is_session_spawn or send_target or is_background_job or may_keep_busy
            or tool_name == AGENT_TOOL):
        return None

    # Current run of this project binding the session, else another project's current run that binds it
    project_info = project.detect(Path(str(payload.get("cwd") or os.getcwd())))
    bound_runs = find_bound_runs(project_info, session_id)
    if not bound_runs:
        return None
    # A start call names its run in the worker's labels or environment: that run decides, wherever the session was opened
    if is_session_spawn:
        call_text = json.dumps(tool_input, ensure_ascii=False)
        bound_runs.sort(key=lambda bound: bound[1].name not in call_text)
    project_info, run, caller = bound_runs[0]
    # A sub-agent's call carries its parent's session id: agent_id, when the input has it, marks the call as made inside a
    # sub-agent; without it a sub-agent is indistinguishable from its session's agent (agent_type is not used: a lead
    # started with --agent may carry it)
    subagent_id = text_field(payload, "agent_id")
    is_worker = caller.role != LEAD_ROLE_NAME or bool(subagent_id)
    if is_name_kill:
        return deny("other sessions share this computer: kill only the pids you started yourself (kill <pid>), "
                    "not build tools, simulators or browsers by name")
    if has_stop_flag:
        stopped = deny_stopped(run, caller.agent_id, is_worker, is_session_spawn or tool_name == AGENT_TOOL,
                               tool_name, tool_input)
        if stopped:
            return stopped
    if may_keep_busy and not subagent_id:
        busy = deny_busy_lead(project_info, run, {session_id, caller.agent_id}, tool_name, tool_input)
        if busy:
            return busy
    # A foreground call only the guard looked at ends here
    if not (is_session_spawn or send_target or is_background_job or tool_name == AGENT_TOOL):
        return None
    if is_session_spawn or send_target:
        # A message names no run: the workers of every run this session gave up stay out of reach
        for _, asked_run, asked_caller in bound_runs if send_target else bound_runs[:1]:
            replaced = deny_former_lead(asked_run, {session_id, asked_caller.agent_id}, send_target)
            if replaced:
                return replaced
        if send_target and not is_background_job:
            return None if is_worker else direct_send_hint(run, send_target, session_id)
    if is_session_spawn:
        return deny_worker_session(project_info) if is_worker else None
    # The lead's own Agent workers are recorded by dispatch and their claim; only a worker's sub-agents are new
    if tool_name == AGENT_TOOL and not is_worker:
        return None
    # Recorded before the call runs: a call denied later by another hook leaves a child that never started (accepted)
    record_child_in_roster(run, caller.agent_id, subagent_id, payload, tool_input)
    return None


def kills_shared_by_name(command: str) -> bool:
    """A command of this line runs pkill / killall against a shared tool; the words inside a quoted text or a file do not count"""
    if not any(program in command for program in KILL_BY_NAME_PROGRAMS):
        return False
    return any(_is_name_kill(words) for words in _simple_commands(command))


def _simple_commands(command: str) -> list:
    """[[word, ...]] per command of a shell line: heredoc bodies and comments dropped, quoted text kept as one word"""
    text = re.sub(r"(<<-?\s*(['\"]?)(\w+)\2[^\n]*)\n.*?^\s*\3\s*$", r"\1", command, flags=re.MULTILINE | re.DOTALL)
    flat, quote, is_comment, previous = [], "", False, " "
    for character in text.replace("\\\n", " "):
        if is_comment:
            is_comment = character != "\n"
        elif quote:
            quote = "" if character == quote else quote
        elif character in "'\"":
            quote = character
        elif character == "#" and previous.isspace():
            is_comment = True
        if not is_comment:
            flat.append(";" if not quote and character in "\n`" else character)
        previous = character
    lexer = shlex.shlex("".join(flat), posix=True, punctuation_chars=True)
    lexer.whitespace_split, lexer.commenters = True, ""
    commands, words = [], []
    try:
        for token in lexer:
            if token and set(token) <= set("();<>|&"):
                commands.append(words)
                words = []
            else:
                words.append(token)
    except ValueError:
        return []  # not a line a shell would take either
    return [*commands, words]


def _is_name_kill(words: list) -> bool:
    index = 0
    while index < len(words) and (words[index] in COMMAND_PREFIXES or re.match(r"\w+=|-|\d", words[index])):
        index += 1
    if index >= len(words):
        return False
    program, arguments = os.path.basename(words[index]), words[index + 1:]
    if program in SHELLS:
        script = next((arguments[at + 1] for at, word in enumerate(arguments[:-1]) if re.fullmatch(r"-\w*c", word)), "")
        return kills_shared_by_name(script)
    # -P keeps pkill to the children of one process; killall -s only lists
    if program not in KILL_BY_NAME_PROGRAMS or any(word.startswith("-P") for word in arguments) or (program == "killall" and "-s" in arguments):
        return False
    return any(SHARED_PROCESS_PATTERN.search(word) for word in arguments if not word.startswith("-"))


def deny_busy_lead(project_info, run: Path, caller_ids: set, tool_name: str, tool_input: dict) -> dict | None:
    """The seated lead is refused foreground waiting and long commands, so the user can always reach it"""
    from orchestra import wait_guard

    seconds = lead_wait_limit(project_info, run, caller_ids)
    if seconds is None:
        return None
    reason = wait_guard.refusal(tool_name, tool_input, seconds)
    return deny(reason) if reason else None


def lead_wait_limit(project_info, run: Path, caller_ids: set) -> float | None:
    """lead.foreground_seconds when the caller holds the lead seat and the guard is on, else None"""
    from orchestra import config, seat

    holder = seat.holder_entry(run)
    if holder is None or not caller_ids & {holder.get("agent_id"), holder.get("session_id")}:
        return None
    effective = config.load(project_info)
    if effective.get("lead.wait_guard") == "off":
        return None
    return float(effective.get("lead.foreground_seconds", 20))


def note_stopped_run(payload: dict) -> dict | None:
    """One line for a session that opens in a project whose runs stand still at a usage limit; names each stopped one"""
    if not has_any_current_run():
        return None
    scripts = find_skill_scripts()
    if scripts is None:
        return None
    sys.path.insert(0, str(scripts))
    from orchestra import project, run_lookup, store, watcher

    key = project.detect(Path(str(payload.get("cwd") or os.getcwd()))).key
    stopped = []
    for record in run_lookup.open_runs():
        if record.project != key and key not in record.listed_projects:
            continue
        # A broken run is skipped, so it does not hide the others
        try:
            why = store.read_json(watcher.state_path(record.path), {}).get("stopped_why")
        except (store.StoreError, OSError, ValueError):
            continue
        if why:
            stopped.append(f"{record.label}: {why}")
    if not stopped:
        return None
    head = "A run of this project stands" if len(stopped) == 1 else f"{len(stopped)} runs of this project stand"
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": (
        f"[pro-orchestra] {head} still: {' | '.join(stopped)} (orchestra_cli.py find shows the way back)")}}


def note_slow_call(event: str, payload: dict, tool_name, tool_input: dict, session_id: str) -> dict | None:
    """A foreground call of the lead that no rule knew but took long: log it and tell the lead once, after the fact"""
    duration = payload.get("duration_ms")
    if (tool_name != BASH_TOOL or tool_input.get("run_in_background") is True or not session_id
            or not isinstance(duration, (int, float)) or duration / 1000 < SHORTEST_SLOW_CALL_SECONDS
            or text_field(payload, "agent_id") or not has_any_current_run()):
        return None
    scripts = find_skill_scripts()
    if scripts is None:
        return None
    sys.path.insert(0, str(scripts))
    from orchestra import project

    bound = find_bound_run(project.detect(Path(str(payload.get("cwd") or os.getcwd()))), session_id)
    if bound is None:
        return None
    project_info, run, caller = bound
    limit = lead_wait_limit(project_info, run, {session_id, caller.agent_id})
    seconds = round(duration / 1000)
    if limit is None or seconds <= limit:
        return None
    log_slow_call(run, seconds)
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": (
        f"That call took {seconds} s and the user could not reach you meanwhile. Next time run it as a job that wakes "
        "you: orchestra_cli.py wait --for \"<command>\"")}}


def log_slow_call(run: Path, seconds: int) -> None:
    """When and how long, never the command (it may hold secrets)"""
    from projectops_paths import prepare_log_dir

    path = prepare_log_dir(SKILL_FOLDER_NAME) / SLOW_CALLS_FILE_NAME
    line = json.dumps({"at": int(time.time()), "seconds": seconds, "run": run.name})
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a", encoding="utf-8") as log:
        log.write(line + "\n")


def find_bound_run(project_info, session_id: str):
    """The first of find_bound_runs, or None"""
    bound_runs = find_bound_runs(project_info, session_id)
    return bound_runs[0] if bound_runs else None


def find_bound_runs(project_info, session_id: str) -> list:
    """(project, run, caller) of every open run whose roster binds the session
    Runs whose lead seat the session gave up come last; before that, runs of the working folder's project come first; a
    worker started outside the repo is found in another project's run
    """
    from orchestra import roster, run_lookup, seat, store

    current, given_up = [], []
    records = sorted(run_lookup.open_runs(), key=lambda record: record.project != project_info.key)
    for record in records:
        # A busy or broken run is skipped, not waited for
        try:
            caller = roster.resolve_session(record.path, session_id, LOCK_TIMEOUT_SECONDS)
            is_given_up = caller is not None and seat.is_former(seat.holder_entry(record.path), {session_id, caller.agent_id})
        except (store.LockTimeoutError, store.StoreError, OSError, ValueError):
            continue
        if caller is not None:
            info = project_info if record.project == project_info.key else project_info_of(record.project, record.path, project_info)
            (given_up if is_given_up else current).append((info, record.path, caller))
    return current + given_up


def project_info_of(project_key: str, run: Path, fallback):
    """The run's project from the root its run.json records (its version.yml decides allow_worker_sessions); no root: no version.yml"""
    from orchestra import project, store

    recorded_root = store.root_of(run)
    detected = project.detect(recorded_root) if recorded_root else None
    return project.ProjectInfo(key=project_key, root=detected.root if detected else fallback.root,
                               version_yml=detected.version_yml if detected else None)


def deny_stopped(run: Path, agent_id: str, is_worker: bool, is_new_agent: bool, tool_name: str,
                 tool_input: dict) -> dict | None:
    """A stopped agent does nothing more but save and report; in a stopped run nobody starts an agent
    Cooperative in a runtime without this hook
    """
    from orchestra import stops

    if stops.read(run)["run"] and is_new_agent:
        return deny("this run is stopped: no new agents until orchestra_cli.py resume --all")
    if not is_worker or not stops.is_stopped(run, agent_id=agent_id):
        return None
    command = str(tool_input.get("command") or "") if tool_name == BASH_TOOL else ""
    if SAVE_OR_REPORT_PATTERN.match(command):
        return None
    return deny("the lead stopped this work: start nothing and change nothing; report what you have, then end your turn")


def has_any_stop_flag() -> bool:
    """Cheap look before the run is bound: any stop.json under the orchestra work folder"""
    from orchestra import store

    base = store.work_dir(store.SKILL_FOLDER_NAME, should_migrate=False)
    return any(base.glob(f"*/{store.RUNS_FOLDER_NAME}/*/stop.json"))


def direct_send_hint(run: Path, target: str, session_id: str) -> dict | None:
    """The lead messages an agent that holds no task of its open run: say once how to put the order on the ledger"""
    from orchestra import ledger, roster, statuses
    from projectops_paths import temp_dir

    digest = hashlib.sha256(f"{run}\n{session_id}".encode("utf-8")).hexdigest()[:32]
    marker = temp_dir(SKILL_FOLDER_NAME) / SEND_HINT_FOLDER_NAME / digest
    if marker.exists():
        return None
    holders = {task.get("agent_id") for task in ledger.list_tasks(run) if task.get("status") in statuses.HELD_STATUSES}
    agents = roster.snapshot(run)["agents"]
    names = [name for agent_id in holders if agent_id
             for name in (agent_id, (agents.get(agent_id) or {}).get("runtime_ref")) if name]
    # A runtime accepts a unique prefix of an id
    if any(name.startswith(target) for name in names):
        return None
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": (
        "[pro-orchestra] A run is open and this agent holds none of its tasks. If this is an order, record it: "
        f"orchestra_cli.py dispatch <task> --session {target} (add the task first).")}}


def deny_former_lead(run: Path, caller_ids: set, target: str | None) -> dict | None:
    """A replaced lead opens no session and gives the run's workers no order; its other work is left alone"""
    from orchestra import roster, seat

    holder = seat.holder_entry(run)
    if not seat.is_former(holder, caller_ids):
        return None
    if target is not None:
        workers = {agent_id: entry for agent_id, entry in roster.snapshot(run)["agents"].items()
                   if agent_id != holder["agent_id"]}
        names = [name for agent_id, entry in workers.items() for name in (agent_id, entry.get("runtime_ref")) if name]
        # A runtime accepts a unique prefix of an id
        if not any(name.startswith(target) or name == f"dispatch:{target}" for name in names):
            return None
    return deny(f"you are no longer the lead of this run, {holder['agent_id']} is: give no more orders")


def deny_worker_session(project_info) -> dict | None:
    """Deny unless allow_worker_sessions is on: a worker's agent sessions come from the lead"""
    from orchestra import config

    if config.load(project_info).get("allow_worker_sessions") is True:
        return None
    return deny("workers do not open agent sessions: ask the lead to start one (orchestra_cli.py dispatch), "
                "or use the in-process Agent tool")


def record_child_in_roster(run: Path, session_agent_id: str, subagent_id: str, payload: dict, tool_input: dict) -> None:
    """Sub-agent (Agent tool) or job (background Bash) under the calling agent; the id comes from the tool call
    No lease: nothing renews it, so the reaper never asks about it; it ends when its parent does
    The caller is the orchestra agent whose runtime_ref is subagent_id when there is one, else the session's agent
    """
    from orchestra import roster, runtimes

    matched = roster.agent_by_runtime_ref(run, subagent_id, LOCK_TIMEOUT_SECONDS) if subagent_id else None
    parent_agent_id = matched.agent_id if matched else session_agent_id
    call_id = str(payload.get("tool_use_id") or "").strip() or uuid.uuid4().hex[:12]
    if payload.get("tool_name") == AGENT_TOOL:
        in_process = next((runtime for runtime in runtimes.detected() if not runtime.is_separate_session), None)
        child = {"id": f"subagent-{call_id}", "kind": roster.KIND_SUBAGENT, "runtime": in_process.name if in_process else None,
                 "label": one_line_label(tool_input.get("description") or tool_input.get("prompt"))}
    else:
        child = {"id": f"job-{call_id}", "kind": roster.KIND_JOB, "label": one_line_label(tool_input.get("command"))}
    roster.register_child(run, parent_agent_id, child, LOCK_TIMEOUT_SECONDS)


def text_field(payload: dict, key: str) -> str:
    """A payload field as trimmed text; empty when it is missing or not text (the input is not trusted to be well formed)"""
    value = payload.get(key)
    return value.strip() if isinstance(value, str) else ""


def one_line_label(value) -> str | None:
    """Line breaks and runs of spaces collapsed, first LABEL_MAX_CHARACTERS characters; None when empty"""
    text = " ".join(str(value or "").split())[:LABEL_MAX_CHARACTERS]
    return text or None


def has_any_current_run() -> bool:
    """Some project under work/orchestra has a current.json (os only: no package import, no git)"""
    from projectops_paths import work_dir

    try:
        with os.scandir(work_dir(SKILL_FOLDER_NAME, should_migrate=False)) as entries:
            return any(os.path.isfile(os.path.join(entry.path, CURRENT_FILE_NAME)) for entry in entries)
    except OSError:
        return False


def find_skill_scripts() -> Path | None:
    """Skill scripts folder: plugin layout (hooks/../skills/...), then the local tool copy"""
    from projectops_paths import projectops_home

    candidates = (HOOKS_FOLDER.parent.joinpath(*SKILL_SCRIPTS_FOLDER),
                  projectops_home() / "tools" / TOOL_COPY_FOLDER_NAME / "scripts")
    return next((candidate for candidate in candidates if (candidate / SKILL_PACKAGE_NAME).is_dir()), None)


def deny(reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": f"[pro-orchestra] {reason}"}}


def read_stdin_text() -> str:
    """Hook input as UTF-8 whatever the console code page is (Windows)"""
    try:
        return sys.stdin.buffer.read().decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        return ""


if __name__ == "__main__":
    sys.exit(main(read_stdin_text()))
