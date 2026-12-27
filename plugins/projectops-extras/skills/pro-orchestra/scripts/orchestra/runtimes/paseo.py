"""Paseo runtime: the lead starts a separate agent session with the Paseo MCP tools
The account is a Paseo provider (claude-b, ...) that usage-guard maps from the profile alias
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Optional, Union

from . import paseo_hosts
from .. import stop_passes
from .. import leases
from .base import (PERMISSIONS_BYPASS, PERMISSIONS_SETTING, MachineTarget, agent_names_in, bash_call,
                   checked_identifier, tool_call)
from ..shell_words import quoted

# Same file usage-guard reads to map profiles to Paseo providers: <home>/.paseo/config.json
PASEO_CONFIG_PARTS = (".paseo", "config.json")
TOOL_NAME_PREFIX = "mcp__paseo__"
# usage-guard pick lists a profile's Paseo providers under agents.paseo
PICK_AGENTS_KEY = "paseo"
# create_agent title limit
TITLE_MAX_CHARACTERS = 60
# Paseo sets this in every agent session it starts
AGENT_ID_ENV = "PASEO_AGENT_ID"
CREATE_TOOL_NAME = f"{TOOL_NAME_PREFIX}create_agent"
SEND_TOOL_NAME = f"{TOOL_NAME_PREFIX}send_agent_prompt"
# Seconds paseo ls may take before lead take goes on without it
START_TIMEOUT_SECONDS = 60
HOME_OVERRIDE_ENV = "PROJECTOPS_HOME"
LIST_TIMEOUT_SECONDS = 8
RUNNING_STATUS = "running"
ALIVE_STATUSES = (RUNNING_STATUS, "initializing")
CLOSED_STATUS = "closed"
# The paseo executable at the start of a shell command: bare, a path, or a quoted path with spaces (.cmd on Windows)
_COMMAND_START = (r"(?:^|[;&|(]|\n)\s*(?:\S+=\S*\s+)*"
                  r"(?:'(?:[^'\n]*[\\/])?paseo(?:\.cmd|\.exe)?'|\"(?:[^\"\n]*[\\/])?paseo(?:\.cmd|\.exe)?\""
                  r"|(?:\S*[\\/])?paseo(?:\.cmd|\.exe)?)")
# A shell command that opens a new agent: `paseo run`, not its help
SPAWN_COMMAND_PATTERN = re.compile(_COMMAND_START + r"\s+run\b(?![^;&|\n]*\s--help)")
# paseo send <id> at the start of a command segment, options may come first
SEND_COMMAND_PATTERN = re.compile(_COMMAND_START + r"\s+send\s+(?:--?[\w-]+(?:[= ](?!-)\S+)?\s+)*?['\"]?([a-zA-Z0-9][\w-]{5,})")
# Paseo mode id that never asks, per provider of the worker's model
BYPASS_MODE_BY_PROVIDER = {"claude": "bypassPermissions", "codex": "full-access", "omp": "full"}
# Agents of an unlimited profile Paseo has a provider for > the mode ids that provider takes (pi has none)
UNLIMITED_AGENT_MODES = {"omp": ("full", "write", "ask"), "pi": ()}
INSTALL_URL = "https://paseo.sh"
# Other machine's OS > the line a person runs there to get a pairing link (--relay: new installs have it off)
# Windows (PowerShell) has an install for one user and one for everybody; on Linux the folder depends on the package
PAIR_COMMANDS = {"macos": f"{paseo_hosts.MACOS_CLI} daemon pair --relay",
                 "windows": (f'& (@("$env:LOCALAPPDATA{paseo_hosts.WINDOWS_USER_CLI}", "{paseo_hosts.WINDOWS_CLI}") | '
                             "Where-Object { Test-Path $_ } | Select-Object -First 1) daemon pair --relay"),
                 "linux": f'"$(command -v paseo || echo {paseo_hosts.LINUX_CLI})" daemon pair --relay'}
# Mode of a worker on another machine when workers.permissions is runtime-default: reviewed automatic. No default is
# inherited there, so a mode is always set
MACHINE_WORKER_MODE = "auto"
REMOTE_STOP_TEXT = ("Stop the current task now. Delete the temporary folder you made, then end with the reply block: "
                    "outcome blocked, with what was not done in not_done.")



def _update_times(rows) -> dict:
    parsed = ((row.get("id"), leases.parse_timestamp(row.get("updatedAt"))) for row in rows)
    return {ref: updated.timestamp() for ref, updated in parsed if updated}


def _has_background_work(row: dict) -> bool:
    """A background command of the row runs; a heartbeat alone is a timer, not work (count includes them)"""
    work = row.get("backgroundWork") or {}
    running = work.get("runningCount")
    return bool(work.get("count") if running is None else running)

class PaseoRuntime:
    name = "paseo"
    capabilities_file = "paseo_capabilities.json"
    is_separate_session = True
    # Ending a session (stop + archive) also ends its sub-agents and background commands
    ends_children_with_session = True
    is_agent_id_assigned_by_dispatch = False
    is_agent_id_runtime_ref = True
    caller_agent_id_env = AGENT_ID_ENV
    can_hand_to_open_worker = False
    can_reach_machines = True
    can_start_from_outside = True
    # An unlimited profile is no usage-guard account: its agent is the Paseo provider itself
    can_start_unlimited_without_account = True
    finds_machine_start = True
    # models: short name > the id to use instead (empty: pass the short name); mode: session mode id (None: Paseo's default)
    default_settings = {"models": {}, "mode": None}
    setting_answers = {"mode": checked_identifier}

    def installed_commands(self, groups: set) -> Optional[tuple]:
        """(version, command names) from paseo --help and the --help of each command group; None without the CLI"""
        cli = paseo_hosts.cli_path()
        version = _cli_text([cli, "--version"]) if cli else None
        if not version:
            return None
        found = set(_help_commands(_cli_text([cli, "--help"])))
        for group in sorted(groups & found):
            found |= {f"{group} {name}" for name in _help_commands(_cli_text([cli, group, "--help"]))}
        return version.strip(), found

    def detect(self) -> bool:
        return Path.home().joinpath(*PASEO_CONFIG_PARTS).is_file()

    def is_caller(self) -> bool:
        return bool(os.environ.get(AGENT_ID_ENV))

    def can_run(self, provider: str) -> bool:
        return True

    def can_run_unlimited(self, agent: str) -> bool:
        """An unlimited profile's agent starts as the Paseo provider of the same name, on the profile's model id"""
        return agent in UNLIMITED_AGENT_MODES

    def report_bridge(self) -> Optional[str]:
        return None

    def agent_name_for(self, pick_candidate: dict, profile_alias: str) -> Optional[str]:
        """First Paseo provider that runs this profile's account (claude-b), or None"""
        names = agent_names_in(pick_candidate, PICK_AGENTS_KEY)
        return names[0] if names else None

    def session_model(self, ref: str) -> Optional[str]:
        cli = paseo_hosts.cli_path()
        answer = _cli_answer([cli, "inspect", ref, "--json"]) if cli else None
        model = answer.get("Model") if isinstance(answer, dict) else None
        return model if isinstance(model, str) and model else None

    def model_name_for(self, model: str, settings: dict) -> str:
        """The short name (opus, sonnet), or the id runtimes.paseo.models maps it to (Paseo lists full ids)"""
        models = settings.get("models")
        mapped = models.get(model) if isinstance(models, dict) else None
        return mapped if isinstance(mapped, str) and mapped else model

    def spawn_call(self, brief: str, profile: str, model: str, cwd: str, env: dict, title: str, settings: dict,
                   brief_path: str = "", provider: str = "", machine: Optional[MachineTarget] = None,
                   effort: Optional[str] = None) -> dict:
        # create_agent has no folder or environment: the agent starts in the lead's workspace, and the labels carry the run
        # No profile: an unlimited one, whose provider is its agent
        name = profile or provider
        tool_input = {"title": title[:TITLE_MAX_CHARACTERS], "provider": f"{name}/{model}", "initialPrompt": brief,
                      "labels": dict(env)}
        if machine is not None:
            return _spawn_on_machine(tool_input, machine, settings, provider, effort)
        # runtimes.paseo.mode wins; else the bypass mode of the provider; else Paseo's agent default applies
        mode = settings.get("mode")
        if not (isinstance(mode, str) and mode):
            mode = _bypass_mode(settings, provider)
        elif not profile and mode not in UNLIMITED_AGENT_MODES.get(provider, ()):
            # omp and pi do not take a subscription agent's mode; a restrictive one must not turn into their bypass mode
            mode = _bypass_mode(settings, provider) if mode in BYPASS_MODE_BY_PROVIDER.values() else None
        session_settings = {"modeId": mode} if isinstance(mode, str) and mode else {}
        if effort:
            session_settings["thinkingOptionId"] = effort
        if session_settings:
            tool_input["settings"] = session_settings
        if not self.is_caller():
            return _cli_spawn(tool_input, brief_path, cwd)
        return tool_call(CREATE_TOOL_NAME, tool_input,
                         note=f"provider is {name}/{model}: if Paseo does not accept that model name, "
                              f"resolve the exact id with list_models and use it in provider")

    def handoff_call(self, brief_path: str, worker_ref: str, title: str) -> Optional[dict]:
        return None

    def open_workers(self, repo_root: str) -> list:
        return []

    def send_call(self, agent_id: str, text: str, machine_ref: Optional[str] = None) -> dict:
        if not self.is_caller() and not machine_ref:
            return _cli_call(["send", agent_id, "--no-wait", "--behavior", "steer", "--prompt", text],
                             f"Send to Paseo agent {agent_id}")
        return tool_call(SEND_TOOL_NAME, _on({"agentId": agent_id, "prompt": text}, machine_ref))

    def without_finish_notice(self, call: dict) -> dict:
        if call.get("tool") == SEND_TOOL_NAME:
            call["input"] = {**call["input"], "notifyOnFinish": False}
        return call

    def wake_command(self, agent_id: str, text: str) -> Optional[list]:
        cli = paseo_hosts.cli_path()
        return [cli, "send", agent_id, "--no-wait", "--behavior", "steer", "--prompt", text] if cli else None

    def status_call(self, agent_id: str, machine_ref: Optional[str] = None) -> dict:
        if not self.is_caller() and not machine_ref:
            return _cli_call(["inspect", agent_id, "--json"], f"Check Paseo agent {agent_id}")
        note = "no answer from that machine means unreachable, not gone" if machine_ref else None
        return tool_call(f"{TOOL_NAME_PREFIX}get_agent_status", _on({"agentId": agent_id}, machine_ref), note=note)

    def stop_call(self, agent_id: str, machine_ref: Optional[str] = None) -> dict:
        if machine_ref:
            # cancel_agent takes no server: the message interrupts the turn, and the worker cleans up itself
            return stop_passes.grant(tool_call(
                f"{TOOL_NAME_PREFIX}send_agent_prompt",
                _on({"agentId": agent_id, "prompt": REMOTE_STOP_TEXT, "activeTurnBehavior": "interrupt"}, machine_ref),
                note="this asks the worker to stop; it is not a kill"))
        if not self.is_caller():
            return _cli_call(["stop", agent_id], f"Stop Paseo agent {agent_id}")
        return tool_call(f"{TOOL_NAME_PREFIX}cancel_agent", {"agentId": agent_id})

    def live_states(self) -> Optional[dict]:
        """paseo ls, archived and background agents included: working while it runs or has background work"""
        rows = _listed_agents()
        if rows is None:
            return None
        return {row.get("id"): row.get("status") in ALIVE_STATUSES or _has_background_work(row)
                for row in rows}

    def ended_refs(self) -> Optional[set]:
        rows = _listed_agents()
        if rows is None:
            return None
        return {row.get("id") for row in rows if row.get("archivedAt")}

    def closed_refs(self) -> Optional[set]:
        rows = _listed_agents()
        if rows is None:
            return None
        return {row.get("id") for row in rows if row.get("status") == CLOSED_STATUS and not row.get("archivedAt")}

    def running_since(self) -> Optional[dict]:
        """{ref: epoch of its last update} of the rows with a turn running"""
        rows = _listed_agents()
        return None if rows is None else _update_times(row for row in rows if row.get("status") == RUNNING_STATUS)

    def last_updates(self) -> Optional[dict]:
        """{ref: epoch of its last update} of every row, idle ones too"""
        rows = _listed_agents()
        return None if rows is None else _update_times(rows)

    def background_refs(self) -> Optional[set]:
        rows = _listed_agents()
        if rows is None:
            return None
        return {row.get("id") for row in rows if _has_background_work(row)}

    def timer_refs(self) -> Optional[set]:
        """Sessions with a heartbeat set: idle now, but they wake themselves. Only the stall check waits for them"""
        rows = _listed_agents()
        if rows is None:
            return None
        return {row.get("id") for row in rows if (row.get("backgroundWork") or {}).get("heartbeatCount")}

    def session_rows(self) -> Optional[dict]:
        cli = paseo_hosts.cli_path()
        rows = _cli_answer([cli, "ls", "--all", "--global", "--json"]) if cli else None
        if not isinstance(rows, list):
            return None
        return {row.get("id"): {"folder": os.path.expanduser(row.get("cwd") or ""),
                                "parent": (row.get("labels") or {}).get("paseo.parent-agent-id"),
                                "is_working": row.get("status") in ALIVE_STATUSES}
                for row in rows if isinstance(row, dict)}

    def end_session(self, agent_id: str) -> bool:
        """stop, then archive: stop alone leaves background and sub-agent commands running; a send brings it back"""
        cli = paseo_hosts.cli_path()
        if not cli:
            return False
        for words in (["stop", agent_id], ["archive", agent_id, "--force"]):
            try:
                completed = subprocess.run([cli, *words], capture_output=True, timeout=START_TIMEOUT_SECONDS, check=False)
            except (OSError, subprocess.SubprocessError):
                return False
        return completed.returncode == 0

    def is_running(self, agent_id: str) -> Optional[bool]:
        """A turn or background work runs now (live_states counts an idle agent as alive); None when it cannot be asked"""
        cli = paseo_hosts.cli_path()
        if not cli:
            return None
        try:
            completed = subprocess.run([cli, "ls", "--all", "--global", "--json"], capture_output=True, encoding="utf-8",
                                       errors="replace", timeout=LIST_TIMEOUT_SECONDS, check=False)
            rows = json.loads(completed.stdout) if completed.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError):
            return None
        row = next((row for row in rows if isinstance(row, dict) and row.get("id") == agent_id), None) if isinstance(rows, list) else None
        if row is None:
            return None
        return row.get("status") == RUNNING_STATUS or _has_background_work(row)

    def start_session(self, title: str, prompt: str, cwd: str, agent_name: str, model: str, settings: dict) -> tuple:
        """paseo run in the workspace of cwd (--cwd is ignored inside a Paseo agent), checked against the folder it names"""
        cli = paseo_hosts.cli_path()
        if not cli:
            return None, "the Paseo CLI was not found"
        folder = os.path.realpath(cwd)
        workspace = _workspace_for(cli, folder)
        if workspace is None:
            return None, "no Paseo workspace for the folder"
        mode = settings.get("mode") or _bypass_mode(settings, agent_name.split("-")[0])
        flags = ["run", "--no-wait", "--json", "--title", title[:TITLE_MAX_CHARACTERS], "--provider", f"{agent_name}/{model}",
                 "--workspace", workspace, *(["--mode", mode] if mode else [])]
        flags += ["--thinking", settings["thinking"]] if settings.get("thinking") else []
        for name, value in (settings.get("labels") or {}).items():
            flags += ["--label", f"{name}={value}"]
        # The new session must see the same runs
        home = os.environ.get(HOME_OVERRIDE_ENV)
        flags += ["--env", f"{HOME_OVERRIDE_ENV}={home}"] if home else []
        answer = _cli_answer([cli, *flags, prompt])
        agent_id = answer.get("agentId") or answer.get("id") if isinstance(answer, dict) else None
        if not agent_id:
            return None, "paseo run gave no agent id"
        if answer.get("cwd") and os.path.realpath(answer["cwd"]) != folder:
            _cli_answer([cli, "stop", agent_id, "--json"])
            return None, "the session opened in another folder and was stopped"
        return agent_id, None

    def send_target(self, tool_name: str, tool_input: dict) -> Optional[str]:
        if tool_name == SEND_TOOL_NAME:
            target = tool_input.get("agentId")
            return target if isinstance(target, str) else None
        command = tool_input.get("command") if tool_name == "Bash" else None
        found = SEND_COMMAND_PATTERN.search(command) if isinstance(command, str) else None
        return found.group(1) if found else None

    def is_spawn_call(self, tool_name: str, tool_input: dict) -> bool:
        if tool_name == "Bash" and isinstance(tool_input, dict):
            return SPAWN_COMMAND_PATTERN.search(str(tool_input.get("command") or "")) is not None
        return tool_name == CREATE_TOOL_NAME

    def resume_schedule_command(self, run_name: str, profile_alias: str, provider: Optional[str], orchestra: str,
                                usage_check: str) -> Optional[str]:
        return None

    # Other machines

    def machines(self) -> Union[list, str]:
        return paseo_hosts.hosts()

    def own_machine_ref(self) -> Optional[str]:
        return paseo_hosts.own_ref()

    def connect_steps(self, os_name: Optional[str]) -> dict:
        all_commands = "; ".join(f"{name}: {command}" for name, command in PAIR_COMMANDS.items())
        return {"app": "Paseo", "install_url": INSTALL_URL, "pair_command": PAIR_COMMANDS.get(os_name or "", all_commands),
                "pair_hint": "an app that already shows that machine can also copy its pairing link (host settings, Pair a device)"}

    def link_ref(self, link: str) -> Optional[str]:
        return paseo_hosts.link_ref(link)

    def register_machine(self, link: str, label: str) -> Optional[str]:
        return paseo_hosts.register(link, label)

    def forget_call(self, ref: str) -> Optional[dict]:
        known, cli = paseo_hosts.hosts(), paseo_hosts.cli_path()
        registration = next((row["registration"] for row in known if row["ref"] == ref), None) if isinstance(known, list) else None
        if not registration or not cli:
            return None
        return bash_call(f"{quoted(cli)} host rm {quoted(registration)}", "Disconnect the machine from Paseo agents here",
                         note="the app's own list of hosts is separate and stays as it is")

    def discovery_calls(self, ref: str) -> dict:
        return {"agents": tool_call(f"{TOOL_NAME_PREFIX}list_agents", {"serverId": ref, "sinceHours": 720, "includeArchived": True},
                                    note="the newest rows show the agent, model and effort that machine uses"),
                "starts": tool_call(f"{TOOL_NAME_PREFIX}list_workspaces", {"serverId": ref},
                                    note="use the id of this project's workspace, else of any; none at all: create_workspace with "
                                         "serverId, isolation local and a folder the user names")}


# PowerShell reads no quoting that Git Bash needs for these, so a title on a Windows command line goes without them
_WINDOWS_TITLE_CHARACTERS = str.maketrans({'"': "'", "\u201c": "'", "\u201d": "'", "\u201e": "'",
                                           "\\": "/", "$": None, "`": None, "!": None})


def _program_word(path: str) -> str:
    """The first word of a command. PowerShell takes a quoted first word as a string, not a program, so a Windows
    path with spaces is written in its short form (unquoted; kept quoted where the volume has no short names)"""
    if os.name == "nt" and " " in path:
        import ctypes
        buffer = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.kernel32.GetShortPathNameW(path, buffer, len(buffer)):
            short = buffer.value.replace("\\", "/")
            if re.fullmatch(r"[A-Za-z0-9_.:/~-]+", short):
                return short
    return quoted(path)


def _cli_call(arguments: list, description: str, note: Optional[str] = None) -> dict:
    """The command line way of a tool: the same thing for a lead that is not inside Paseo"""
    command = " ".join([_program_word(paseo_hosts.cli_path() or "paseo"), *(quoted(word) for word in arguments)])
    return bash_call(command, description, note=note)


def _cli_spawn(tool_input: dict, brief_path: str, cwd: str) -> dict:
    """paseo run with what create_agent would get"""
    settings = tool_input.get("settings") or {}
    folder, cli = os.path.realpath(cwd), paseo_hosts.cli_path()
    workspace = _workspace_for(cli, folder, should_create=False) if cli else None
    title = tool_input["title"]
    if os.name == "nt":
        title = title.translate(_WINDOWS_TITLE_CHARACTERS)
    flags = ["run", "--no-wait", "--json", "--title", title, "--provider", tool_input["provider"],
             *(["--workspace", workspace] if workspace else ["--cwd", folder])]
    flags += ["--mode", settings["modeId"]] if settings.get("modeId") else []
    flags += ["--thinking", settings["thinkingOptionId"]] if settings.get("thinkingOptionId") else []
    for name, value in tool_input["labels"].items():
        flags += ["--label", f"{name}={value}"]
    call = _cli_call(flags, f"Start Paseo agent: {tool_input['title']}",
                     note="started from outside Paseo: the phone app shows it at the top level, not under you; "
                          f"check that the cwd it prints is {folder} (another folder: stop it and tell the user), then record "
                          "the id with agent register --runtime-ref")
    # One line naming the brief file, never a shell substitution: PowerShell cuts a multi-line one into pieces
    prompt = tool_input["initialPrompt"]
    if brief_path:
        prompt = prompt.replace(brief_path, brief_path.replace("\\", "/"))
    call["input"]["command"] += f" {quoted(prompt)}"
    return call


def _listed_agents() -> Optional[list]:
    """Every agent row of paseo ls, archived ones included; None when the list cannot be read"""
    cli = paseo_hosts.cli_path()
    if not cli:
        return None
    try:
        completed = subprocess.run([cli, "ls", "--all", "--global", "--json"], capture_output=True, encoding="utf-8",
                                   errors="replace", timeout=LIST_TIMEOUT_SECONDS, check=False)
        rows = json.loads(completed.stdout) if completed.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else None


def _cli_text(command: list) -> str:
    """What a paseo command prints, "" when it fails"""
    try:
        completed = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                                   timeout=START_TIMEOUT_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return completed.stdout if completed.returncode == 0 else ""


def _help_commands(help_text: str) -> list:
    """Names under "Commands:" of a --help text; "help" itself is left out"""
    _before, _found, listed = help_text.partition("\nCommands:\n")
    rows = (line for line in listed.splitlines() if line.startswith("  ") and not line.startswith("   "))
    return [name for name in (line.split()[0].split("|")[0] for line in rows) if name != "help"]


def _cli_answer(command: list):
    """The JSON a paseo command prints, or None"""
    try:
        completed = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                                   timeout=START_TIMEOUT_SECONDS, check=False)
        return json.loads(completed.stdout) if completed.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _workspace_for(cli: str, folder: str, should_create: bool = True) -> Optional[str]:
    """The local workspace of the folder; created when there is none and should_create"""
    rows = _cli_answer([cli, "workspace", "ls", "--json"])
    found = next((row for row in rows or [] if isinstance(row, dict) and row.get("isolation") == "local"
                  and os.path.realpath(row.get("cwd") or "") == folder), None)
    if found is None and should_create:
        found = _cli_answer([cli, "workspace", "create", "--isolation", "local", "--path", folder, "--json"])
    return found.get("workspaceId") if isinstance(found, dict) else None


def _on(tool_input: dict, machine_ref: Optional[str]) -> dict:
    return {**tool_input, "serverId": machine_ref} if machine_ref else tool_input


def _bypass_mode(settings: dict, provider: str) -> Optional[str]:
    """The never-asking mode of the provider when workers.permissions is bypass, else None"""
    return BYPASS_MODE_BY_PROVIDER.get(provider) if settings.get(PERMISSIONS_SETTING) == PERMISSIONS_BYPASS else None


def _spawn_on_machine(tool_input: dict, machine: MachineTarget, user_settings: dict, provider: str,
                      effort: Optional[str]) -> dict:
    """create_agent on the other machine: its own agent name, a workspace it has, a mode that is set (no default is inherited)"""
    settings = {"modeId": machine.mode or _bypass_mode(user_settings, provider) or MACHINE_WORKER_MODE}
    if machine.effort or effort:
        settings["thinkingOptionId"] = machine.effort or effort
    remote_input = {**tool_input, "settings": settings, "notifyOnFinish": True}
    if machine.start:
        remote_input["workspaceId"] = machine.start
    return tool_call(CREATE_TOOL_NAME, _on(remote_input, machine.ref),
                     note="its final reply comes back with the finished notification; an unknown workspace means the saved start is "
                          "gone: look it up again and run machine add with --start")


RUNTIME = PaseoRuntime()
