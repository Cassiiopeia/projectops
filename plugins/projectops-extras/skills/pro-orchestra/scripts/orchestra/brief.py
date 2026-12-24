"""Worker brief: the fixed rules every worker gets (preamble), then the order and the skills that fit its kind
The preamble stays short: one line per rule, at most PREAMBLE_MAX_LINES lines
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import points, project, runtimes, style
from .config import Effective, load as load_config
from .projectops_paths import bin_dir
from .shell_words import quoted

PREAMBLE_MAX_LINES = 15
# runs/<run-id>/files/: what workers write for themselves
FILES_FOLDER_NAME = "files"
# The fixed entry point under the projectops home, and the folders that mark an installed plugin
ENTRY_FILE_NAME = "projectops_cli.py"
INSTALLED_PATH_PARTS = {"plugins", "cache"}
# A brief above this size is named in the dispatch answer
BRIEF_WARNING_BYTES = 6 * 1024
# orchestra_cli.py sits one folder above this package
CLI_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "orchestra_cli.py"
# Task kind > skills the worker should use for it
SKILL_HINTS_BY_KIND = {
    "implement": (("pro-init-worktree", "work in your own worktree, never in the lead's folder"),),
    "verify": (("pro-launch", "devices, capture and servers"), ("pro-agent-test", "walk the app, web or server through")),
    "ops": (("pro-github", "issues, PRs, labels"), ("pro-commit", "commits"), ("pro-report", "the report")),
}
# Failure reasons of earlier attempts shown to a retrying worker (newest last)
FAILURES_SHOWN = 2
# Longest value (title, path, reason, command) copied into the brief, cut after whitespace is collapsed
BRIEF_VALUE_MAX_CHARACTERS = 300
NO_FORBIDDEN_COMMANDS_TEXT = "none set by the project"
# Holds whether or not the worker is asked for permission: with workers.permissions=bypass nothing else stops these
# Body shared with the brief of a worker on another machine (reply_brief.py)
SAFETY_TEXT = ("No permission prompt may stop you, so hold these yourself: no force push, reset --hard, checkout . or "
               "git clean; delete only what your task created; never print or send secrets or personal data; publish, "
               "message, release or buy nothing the order does not ask for; never close a browser or process you did not "
               "start; when unsure, report and stop.")
SAFETY_LINE = f"13. {SAFETY_TEXT}"


def device_rule_text(command_flags: str) -> str:
    """Devices: pro-launch only, a real phone or simulator by lock first (the lock name = pro-launch's device key), a store app never overwritten
    command_flags: the --run/--agent-id flags the lock command needs ('' when the worker's environment tells them)
    """
    return (f"Devices (emulator, simulator, browser) only through pro-launch. A build, test or video analysis takes a heavy slot: ORCH lock run heavy{command_flags} -- <command>. "
            "A real phone or simulator another task may use: first "
            f"ORCH lock take device:<serial in lowercase>{command_flags} (go on only when the JSON ok is true; lock_held: run ORCH lock wait with the same arguments as a background command and go on when it returns; no polling script, never share), release it when done. "
            "On a phone: flutter build apk, then pro-launch app install (it refuses a store app); flutter run or adb install only after "
            "pro-launch device preflight --device <serial> --package <your build's own id> answers ok. Never overwrite, downgrade or "
            "uninstall an app installed from a store: give your build its own package id (flavor or applicationIdSuffix).")
# Blocked by a dialog: the same order as skills/references/common-rules.md
DIALOG_LINE = ("14. An OS dialog, permission prompt or app setting in your way: try pro-desktop-control yourself first, say what "
               "failed, only then ask, and only for a password, biometrics or a missing Accessibility grant.")
# A worker in its own agent session reads its ids from the environment: the runtime's agent id variable, the session id
OWN_SESSION_ID_REFERENCE = runtimes.session_id_reference()
# Roster kind of the worker when it records its worktree (agent register --kind): own session or in-process sub-agent
OWN_SESSION_KIND = "session"
SUBAGENT_KIND = "subagent"


@dataclass(frozen=True)
class WorkerPlacement:
    """Where the worker runs, so its claim records it; checkpoint_dir: where it saves per-item results, repo_root: where it works
    agent_id: assigned by dispatch when the worker cannot read an id of its own (sub-agent, CLI-started tab); None: read from its environment
    lead_agent_id: the parent a worker records its worktree under (None: the worker looks the lead up with whois)
    """
    runtime: Optional[str] = None
    profile: Optional[str] = None
    model: Optional[str] = None
    checkpoint_dir: Optional[Path] = None
    repo_root: Optional[Path] = None
    agent_id: Optional[str] = None
    lead_agent_id: Optional[str] = None
    hint: Optional[str] = None  # the assign entry's note for this tool or model
    allow_overlap: bool = False  # the lead allowed sharing files with a running task: the worker's claim says so


def cli_command() -> str:
    """Command prefix of the worker's CLI (paths quoted: they may hold spaces)
    An installed plugin is reached through the fixed short entry, which runs the newest version; a checkout keeps its own path
    """
    entry = bin_dir() / ENTRY_FILE_NAME
    if INSTALLED_PATH_PARTS <= set(CLI_SCRIPT_PATH.parts) and entry.is_file():
        return f"{quoted(sys.executable)} {quoted(str(entry))} orchestra"
    return f"{quoted(sys.executable)} {quoted(str(CLI_SCRIPT_PATH))}"


def one_line(value, limit: int = BRIEF_VALUE_MAX_CHARACTERS) -> str:
    """Whitespace and line breaks collapsed to single spaces, cut at limit characters (a value cannot add lines to the brief)"""
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def forbidden_commands(effective: Effective) -> tuple:
    """(commands, problem) from the forbid setting: text counts as one entry, null as none
    Anything else is ignored: problem says what, so the caller can warn (None when nothing was ignored)
    """
    value = effective.get("forbid")
    if value is None:
        return [], None
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return [], f"{type(value).__name__} is not text or a list of text"
    commands = [entry for entry in value if isinstance(entry, str) and entry.strip()]
    ignored_count = sum(1 for entry in value if not isinstance(entry, str))
    return commands, f"{ignored_count} entries are not text" if ignored_count else None


def build(task: dict, effective: Effective, run_id: str, role: str, placement: WorkerPlacement = WorkerPlacement(),
          project_key: str = "") -> str:
    """Preamble > blank line > the order (title, kind, scope, dependencies, earlier attempts) > skill hints > work style"""
    sections = ["\n".join(preamble_lines(task, effective, run_id, role, placement)), "\n".join(order_lines(task))]
    rules = _review_lines(task, effective.style)
    if rules:
        sections.append("\n".join(rules))
    skills = _skill_lines(task["kind"])
    if skills:
        sections.append("\n".join(skills))
    if placement.hint:
        sections.append(f"For this work: {one_line(placement.hint)}")
    work_style = work_style_lines(task, effective, project_key)
    if work_style:
        sections.append("\n".join(work_style))
    return "\n\n".join(sections) + "\n"


def forbidden_for(task: dict, effective: Effective) -> list:
    """Commands the run forbids, plus those of the task's own repository (add --repo)"""
    commands, _ = forbidden_commands(effective)
    if task.get("repo"):
        own, _ = forbidden_commands(load_config(project.detect(Path(task["repo"]))))
        commands = commands + [entry for entry in own if entry not in commands]
    return commands


def work_style_lines(task: dict, effective: Effective, project_key: str) -> list:
    """The work style section of the task's own repository (add --repo), else of the run's project"""
    if not task.get("repo"):
        return style.brief_lines(effective.style, task["kind"], project_key)
    own = project.detect(Path(task["repo"]))
    return style.brief_lines(load_config(own).style, task["kind"], own.key)


def preamble_lines(task: dict, effective: Effective, run_id: str, role: str, placement: WorkerPlacement) -> list:
    task_id = task["id"]
    forbidden = forbidden_for(task, effective)
    forbidden_text = ", ".join(json.dumps(one_line(entry), ensure_ascii=False) for entry in forbidden) \
        or NO_FORBIDDEN_COMMANDS_TEXT
    checkpoint_place = f"{placement.checkpoint_dir}/{task_id}/" if placement.checkpoint_dir \
        else f"checkpoints/{task_id}/ in the run folder"
    # Shell words: every value is quoted, the environment references stay double-quoted so the shell expands them
    agent_reference = quoted(placement.agent_id) if placement.agent_id else _own_agent_id_reference(placement)
    task_word, run_flag, role_word = quoted(task_id), f"--run {quoted(run_id)}", quoted(role)
    # A worker with its own session is found by it after claim: later commands name neither run nor agent
    is_found_by_session = _has_own_session(placement)
    later_run = "" if is_found_by_session else f" {run_flag}"
    later_agent = "" if is_found_by_session else f" --agent-id {agent_reference}"
    fallback_note = (f" No session id? Add {run_flag} --agent-id {agent_reference} to the later commands."
                     if is_found_by_session else "")
    # A task of another repository (portfolio run) is worked there, not in the run's folder
    work_root = task.get("repo") or placement.repo_root
    workplace = f"Work in {work_root}" if work_root else "Work inside this repo"
    return [
        f"Orchestra run {run_id}: you are the {role}, your task is {task_id}. {workplace} (a worktree of it is fine). "
        f"ORCH below stands for: {cli_command()}{fallback_note}",
        f"1. First command, before anything else: ORCH claim {task_word} {run_flag} --role {role_word} "
        f"--agent-id {agent_reference}{_session_flag(placement)}{_placement_flags(placement)} {_ids_note(placement)}",
        f"2. At every step: ORCH heartbeat {task_word}{later_run}{later_agent} --step '<next safe step>' (renews your lease, no secrets).",
        f"3. When done, write the summary (up to {effective.style.report_max_lines} lines) to a file and run: ORCH report {task_word}{later_run}"
        f"{later_agent} --summary-file <file> --path <result file> (one --path per file). "
        "Inline --summary text must be in single quotes: backticks and $ inside double quotes run commands.",
        f"4. If you cannot finish, write the reason to a file and run: ORCH fail {task_word}{later_run}"
        f"{later_agent} --reason-file <file> (--reason follows the same quoting rule).{_report_bridge(placement)}",
        f"5. Your reply is up to {effective.style.report_max_lines} lines plus file paths; anything larger goes into a file, never into the reply.{_files_note(placement)}",
        f"6. Touch only the task's scope: {', '.join(one_line(entry) for entry in task['scope'])}. "
        "Start no separate agent session; in-process sub-agents are fine.",
        f"7. {device_rule_text(f'{later_run}{later_agent}')}",
        f"8. Never run these commands: {forbidden_text}.",
        f"9. A job with several items or over about 10 minutes: save each item's result under {checkpoint_place} "
        "as you go, and resume from the last saved item if you are restarted.",
        f"10. Messages go only to the lead, through ORCH send{later_run} --from {role_word} --to lead --kind <kind> "
        f"--task {task_word} --text-file <file> (then make the call it returns). Kinds: order (lead to you: answer with one "
        "report or one question), question (you to lead: one answer comes back), report and answer (nothing comes back). "
        "An urgent message cannot reach you inside a long command: anything over about a minute (CI, actions wait, "
        f"deploy-status --wait, a build) runs as ORCH wait{later_run}{later_agent} --for '<command>', then end your turn; it wakes "
        "you when done (a sub-agent, or no_wake_way: a background command).",
        '11. Never send an acknowledgement ("got it"). A question for the user goes to the lead (--kind question), who records '
        "it with decide add; never edit run files by hand.",
        _worktree_line(run_id, agent_reference, placement),
        SAFETY_LINE,
        DIALOG_LINE,
    ]


def _report_bridge(placement: WorkerPlacement) -> str:
    """What the worker's runtime needs after report or fail to wake the lead ('' when the report alone does)"""
    runtime = runtimes.get(placement.runtime) if placement.runtime else None
    bridge = runtime.report_bridge() if runtime else None
    return f" {bridge}" if bridge else ""


def _files_note(placement: WorkerPlacement) -> str:
    """The run's folder for a worker's own files, so they are removed with the run"""
    return f" Write your own files under {placement.checkpoint_dir.parent / FILES_FOLDER_NAME}/." if placement.checkpoint_dir else ""


def _worktree_line(run_id: str, agent_reference: str, placement: WorkerPlacement) -> str:
    """Line 12: a worker in its own worktree records it, so a takeover after a loss starts there"""
    runtime = runtimes.get(placement.runtime) if placement.runtime else None
    is_own_session = runtime.is_separate_session if runtime else not placement.agent_id
    kind = OWN_SESSION_KIND if is_own_session else SUBAGENT_KIND
    run_flag = f"--run {quoted(run_id)}"
    later_run = "" if _has_own_session(placement) else f" {run_flag}"
    parent = quoted(placement.lead_agent_id) if placement.lead_agent_id else f"<lead agent id from: ORCH whois {run_flag} --role lead>"
    return (f"12. If you work in a worktree, record it right after claiming: ORCH agent register{later_run} "
            f"--parent {parent} --id {agent_reference} --kind {kind} --worktree <path>")


def _session_flag(placement: WorkerPlacement) -> str:
    """Only a worker in its own session binds one (an in-process sub-agent shares the lead's session)"""
    return f" --session {OWN_SESSION_ID_REFERENCE}" if _has_own_session(placement) else ""


def _has_own_session(placement: WorkerPlacement) -> bool:
    """Read from the environment, or assigned an id but running in a separate session (a new tab)"""
    runtime = runtimes.get(placement.runtime) if placement.runtime else None
    return not placement.agent_id or bool(runtime and runtime.is_separate_session)


def _ids_note(placement: WorkerPlacement) -> str:
    if placement.agent_id:
        return f"(your agent id {placement.agent_id} is assigned: use it as given)"
    return "(an id variable is empty: use the id your runtime shows, or ask the lead before claiming)"


def _own_agent_id_reference(placement: WorkerPlacement) -> str:
    """Quoted shell reference to the worker's own agent id: its runtime's variable, else the session id"""
    runtime = runtimes.get(placement.runtime) if placement.runtime else None
    name = runtime.caller_agent_id_env if runtime else None
    return f'"${name}"' if name else runtimes.session_id_reference()


def _placement_flags(placement: WorkerPlacement) -> str:
    flags = [f"--{name} {quoted(value)}" for name, value in (("runtime", placement.runtime), ("profile", placement.profile),
                                                     ("model", placement.model)) if value]
    if placement.allow_overlap:
        flags.append("--allow-overlap")
    return "".join(f" {flag}" for flag in flags)


def order_lines(task: dict) -> list:
    lines = [f"Order: {one_line(task['title'])}",
             f"Kind: {task['kind']}. Scope: {', '.join(one_line(entry) for entry in task['scope'])}."]
    if task.get("repo") and not task.get("machine"):
        lines.append(f"Repository of this task (work there; its rules are the ones below): {one_line(task['repo'])}")
    if task.get("depends_on"):
        lines.append(f"Already verified: {', '.join(one_line(entry) for entry in task['depends_on'])}.")
    if task.get("order"):
        lines += ["", task["order"], ""]
    lines += _resume_lines(task.get("resume"))
    return lines + failure_lines(task)


def failure_lines(task: dict) -> list:
    """The newest failure reasons of earlier attempts, for a worker that tries again"""
    failures = ((task.get("result") or {}).get("failures") or [])[-FAILURES_SHOWN:]
    return [f"Earlier attempt failed ({one_line(failure.get('time'))}): {one_line(failure.get('reason'))}"
            for failure in failures if isinstance(failure, dict)]


def _resume_lines(resume) -> list:
    """A task taken over from a lost worker: where that worker left its work"""
    kept = {key: value for key, value in resume.items() if value} if isinstance(resume, dict) else {}
    if not kept:
        return []
    return ["Continue from the earlier worker, do not start over: "
            + ", ".join(f"{key} {one_line(value)}" for key, value in kept.items()) + "."]


def _review_lines(task: dict, work_style) -> list:
    """What the lead's decisions on this task mean for the worker"""
    lines = []
    if task.get("design", {}).get("approved_at"):
        lines += ["Approved design:", *[f"- {one_line(line)}" for line in task["design"]["lines"]]]
    elif task["kind"] in [*work_style.design_first, *work_style.shared_design_first]:
        lines.append("Design first: before changing anything run ORCH report with --design-file <file> (at most 20 lines), "
                     "then wait until the lead approves it or sends points.")
    waiting = points.open_points(task)
    if waiting:
        lines.append("Points the lead has not accepted yet (answer the unanswered ones with --answers-file, "
                     "'1: done' or '1: not done - why'):")
        lines += [f"- {point['n']}: {one_line(point['text'])} ({one_line(point.get('answer') or 'unanswered')})" for point in waiting]
    if task.get("minutes"):
        lines.append(f"Time limit: {task['minutes']:g} minutes. Past it the lead decides whether you go on.")
    return lines


def _skill_lines(kind: str) -> list:
    hints = SKILL_HINTS_BY_KIND.get(kind, ())
    return ["Skills for this kind:"] + [f"- {skill}: {purpose}" for skill, purpose in hints] if hints else []
