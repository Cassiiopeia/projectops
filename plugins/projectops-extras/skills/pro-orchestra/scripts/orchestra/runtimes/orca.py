"""Orca runtime: the lead starts a worker tab, or hands a task to an open idle tab, through Orca's orchestration CLI
Calls are Bash commands (orca orchestration worker-start, send, worker-show, worker-stop) the lead runs; reading the open tabs
is the only command run here. Accounts are host-wide in Orca: `orca account select` applies to agents launched after it
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import time
from pathlib import Path
from typing import Optional

from .base import CONFIG_FOLDER_PREFIX, PERMISSIONS_BYPASS, PERMISSIONS_SETTING, agent_names_in, bash_call
from ..shell_words import quoted

# Calls run in the agent's Bash tool, a POSIX shell on every OS (Git Bash on Windows): POSIX quoting, never list2cmdline

CLI_NAME = "orca"
# The CLI the macOS app ships: the app does not put it on PATH
MACOS_CLI = "/Applications/Orca.app/Contents/Resources/bin/orca"
# worker-list liveness or state of a worker that no longer works
ENDED_STATES = ("exited", "stopped")
# Seconds worker-stop may take
END_TIMEOUT_SECONDS = 30
# Orca sets this in every terminal it starts: the terminal's own handle (term_...)
TERMINAL_HANDLE_ENV = "ORCA_TERMINAL_HANDLE"
# usage-guard pick lists a profile's Orca account names under agents.orca
PICK_AGENTS_KEY = "orca"
# usage-guard provider (or the agent of an unlimited profile) > Orca agent id; runtimes.orca.agents overrides it
# (for example {"claude": "omp"}). omp and pi take a provider/id --model and map --effort to their thinking level
AGENT_BY_PROVIDER = {"claude": "claude", "codex": "codex", "antigravity": "antigravity", "omp": "omp", "pi": "pi"}
# Orca agents whose account `orca account select` can switch
ACCOUNT_SELECT_AGENTS = ("claude", "codex", "opencode", "devin", "antigravity")
# Receipt prefix of a worker the lead started: send, status and stop take dispatch:<id>
DISPATCH_REF_PREFIX = "dispatch:"
# Agent states of an open tab that can take a task (idle after its last turn)
IDLE_AGENT_STATES = ("done", "idle")
# Reading the open tabs must not stall dispatch: one budget for both list commands
LIST_BUDGET_SECONDS = 8
TITLE_MAX_CHARACTERS = 60
# How long a tab opened with its own account may take until the agent waits for input
TAB_READY_TIMEOUT_MILLISECONDS = 90000
SUBJECT_MAX_CHARACTERS = 80
# Commands that open an Orca agent session (the lineage hook denies them to workers): only at the start of a command segment,
# so echo or grep of the phrase is not one
SPAWN_COMMAND_PATTERN = re.compile(r"(?:^|[;&|(]|\n)\s*(?:\S+=\S*\s+)*(?:\S*/)?orca\s+(?:orchestration\s+worker-start|agent\s+launch)\b")


# orca orchestration send --to <id> and orca terminal send --terminal <handle>, at the start of a command segment
SEND_COMMAND_PATTERN = re.compile(r"(?:^|[;&|(]|\n)\s*(?:\S+=\S*\s+)*(?:['\"])?(?:\S*/)?orca(?:['\"])?\s+(?:orchestration|terminal)\s+send\b[^;&|\n]*?"
                                  r"--(?:to|terminal)[= ]['\"]?([\w:.-]+)")


# Minutes between the scheduled looks at the usage limit while a lead waits for its window to reset
RESUME_POLL_MINUTES = 5
# A full model id carries a version number; short names (opus, sonnet) do not
VERSIONED_MODEL_PATTERN = re.compile(r"\d")


class OrcaRuntime:
    name = "orca"
    is_separate_session = True
    is_agent_id_assigned_by_dispatch = True
    is_agent_id_runtime_ref = False
    caller_agent_id_env = TERMINAL_HANDLE_ENV
    can_hand_to_open_worker = True
    # Its remote servers are not used: workers on them have not been tried
    can_reach_machines = False
    can_start_from_outside = False
    finds_machine_start = False
    # agents: provider > Orca agent id (adds to AGENT_BY_PROVIDER); models: short name > Orca model id (unmapped: no --model)
    default_settings = {"agents": {}, "models": {}}
    setting_answers: dict = {}
    profile_refusal_code = "orca_profile_unavailable"
    # An unlimited profile is no usage-guard account: nothing to select or open
    can_start_unlimited_without_account = True
    profile_refusal_next = ("add that account in Orca (orca account add) and map it (usage-guard agent-map set), "
                            "name another profile, or another runtime")

    def detect(self) -> bool:
        """Inside an Orca terminal with the orca CLI on PATH"""
        return bool(os.environ.get(TERMINAL_HANDLE_ENV)) and shutil.which(CLI_NAME) is not None

    def is_caller(self) -> bool:
        return bool(os.environ.get(TERMINAL_HANDLE_ENV))

    def can_run(self, provider: str) -> bool:
        return provider in AGENT_BY_PROVIDER

    def can_run_unlimited(self, agent: str) -> bool:
        """An unlimited profile's agent starts with --agent <agent> --model <its model id>, no account switch"""
        return agent in AGENT_BY_PROVIDER

    def report_bridge(self) -> Optional[str]:
        """Orca wakes the lead on a worker's worker_done message, not on the orchestra report: send both"""
        return ("You run in an Orca worker pane: after report (or fail) send Orca's worker_done once, with the task and "
                "dispatch ids Orca gave you: orca orchestration send --type worker_done --subject '<task id> reported' "
                "--body '<one line>' --task-id <taskId> --dispatch-id <dispatchId> --outcome succeeded (failed after fail).")

    def agent_name_for(self, pick_candidate: dict, profile_alias: str) -> Optional[str]:
        """The Orca account mapped to the profile (usage-guard agent-map orca); without one, how to start it anyway
        "" Orca's own selection (the provider has one account), a config folder to open the tab with, None when neither
        """
        names = agent_names_in(pick_candidate, PICK_AGENTS_KEY)
        return names[0] if names else _unmapped_route(profile_alias)

    def session_model(self, ref: str) -> Optional[str]:
        return None

    def model_name_for(self, model: str, settings: dict) -> str:
        """The Orca model id runtimes.orca.models maps the name to; an unmapped full id (it has a version number) or Claude
        family name (the claude CLI takes it) goes as it is, any other short name gives "" (the agent's own default):
        a free login (Antigravity) may offer no choice
        """
        from ..assign import FAMILY_TIERS

        models = settings.get("models")
        mapped = models.get(model) if isinstance(models, dict) else None
        if isinstance(mapped, str) and mapped:
            return mapped
        return model if model in FAMILY_TIERS or VERSIONED_MODEL_PATTERN.search(model) else ""

    def spawn_call(self, brief: str, profile: str, model: str, cwd: str, env: dict, title: str, settings: dict,
                   brief_path: str = "", provider: str = "", effort: Optional[str] = None) -> dict:
        agent = _agent_for(provider, settings)
        if profile.startswith(CONFIG_FOLDER_PREFIX):
            return _tab_spawn_call(profile[len(CONFIG_FOLDER_PREFIX):], model, cwd, title, settings, brief_path, effort)
        words = [CLI_NAME, "orchestration", "worker-start", "--spec-file", shlex.quote(brief_path), "--task-title",
                 shlex.quote(title[:TITLE_MAX_CHARACTERS]), "--agent", shlex.quote(agent), "--worktree", shlex.quote(f"path:{cwd}"), "--json"]
        if model:
            # --effort is only accepted together with --model
            words[-1:-1] = ["--model", shlex.quote(model), *(["--effort", shlex.quote(effort)] if effort else [])]
        command = " ".join(words)
        notes = [f"the receipt's dispatchId is the worker: record it with agent register --runtime-ref {DISPATCH_REF_PREFIX}<dispatchId>"]
        if profile and agent in ACCOUNT_SELECT_AGENTS:
            # Host-wide switch: agents launched after it use this account, so it runs right before the launch
            command = f"{CLI_NAME} account select --agent {shlex.quote(agent)} --account {shlex.quote(profile)} --json && {command}"
            notes.append("account select is host-wide: agents started after it use that account")
        # worker-start has no permission flag: Orca adds the arguments of its own agent settings (agentDefaultArgs)
        if settings.get(PERMISSIONS_SETTING) == PERMISSIONS_BYPASS:
            notes.append("Orca takes permissions from its own settings: if this worker asks for approval, add the "
                         "agent's skip-permissions argument to Orca's default arguments for it")
        if not model:
            notes.append("no --model: the agent starts on its own default; map runtimes.orca.models to an id from "
                         "`orca agent models` to pin one")
        return bash_call(command, f"Start Orca {agent} worker: {title[:TITLE_MAX_CHARACTERS]}", note="; ".join(notes))

    def handoff_call(self, brief_path: str, worker_ref: str, title: str) -> Optional[dict]:
        command = " ".join([CLI_NAME, "orchestration", "worker-start", "--spec-file", shlex.quote(brief_path), "--task-title",
                            shlex.quote(title[:TITLE_MAX_CHARACTERS]), "--terminal", shlex.quote(worker_ref), "--json"])
        return bash_call(command, f"Hand task to open Orca tab: {title[:TITLE_MAX_CHARACTERS]}",
                         note=f"the open tab keeps its own account and model; its runtime ref is the tab itself ({worker_ref}), "
                              "so a stop only asks it and never closes the user's tab")

    def open_workers(self, repo_root: str) -> list:
        """Idle agent tabs in this repo other than the caller's own: [{ref: terminal handle, agent, title}]"""
        deadline = time.monotonic() + LIST_BUDGET_SECONDS
        agents = [agent for agent in _cli_json(["agent", "list", "--json"], deadline).get("agents") or []
                  if isinstance(agent, dict) and agent.get("state") in IDLE_AGENT_STATES]
        if not agents:
            return []
        terminals = _cli_json(["terminal", "list", "--json"], deadline).get("terminals") or []
        # agent list keys a tab by paneKey; terminal list by tabId:leafId
        handle_by_pane = {f"{terminal.get('tabId')}:{terminal.get('leafId')}": terminal.get("handle") for terminal in terminals
                          if isinstance(terminal, dict)}
        own_handle = os.environ.get(TERMINAL_HANDLE_ENV)
        root = _normalized(repo_root)
        found = []
        for agent in agents:
            handle = handle_by_pane.get(agent.get("paneKey"))
            worktree_path = str(agent.get("worktreeId") or "").partition("::")[2]
            if not handle or handle == own_handle or _normalized(worktree_path) != root:
                continue
            found.append({"ref": handle, "agent": agent.get("agent"), "title": agent.get("title")})
        return found

    def send_call(self, agent_id: str, text: str) -> dict:
        subject = (text.splitlines()[0] if text else "")[:SUBJECT_MAX_CHARACTERS] or "orchestra"
        command = " ".join([_cli_word(), "orchestration", "send", "--to", shlex.quote(agent_id), "--subject", shlex.quote(subject),
                            "--body", shlex.quote(text), "--json"])
        return bash_call(command, f"Send to Orca worker {agent_id}")

    def without_finish_notice(self, call: dict) -> dict:
        # 이 런타임은 전송 시 완료 알림을 예약하지 않는다.
        return call

    def wake_command(self, agent_id: str, text: str) -> Optional[list]:
        """`orchestration send`: the Orca help says never to type into an agent's input"""
        cli = _installed_cli()
        if cli is None:
            return None
        subject = (text.splitlines()[0] if text else "")[:SUBJECT_MAX_CHARACTERS] or "orchestra"
        return [cli, "orchestration", "send", "--to", agent_id, "--subject", subject, "--body", text, "--json"]

    def status_call(self, agent_id: str) -> dict:
        if agent_id.startswith(DISPATCH_REF_PREFIX):
            command = f"{_cli_word()} orchestration worker-show --dispatch {shlex.quote(agent_id[len(DISPATCH_REF_PREFIX):])} --json"
        else:
            command = f"{_cli_word()} terminal show --terminal {shlex.quote(agent_id)} --json"
        return bash_call(command, f"Check Orca worker {agent_id}", note="alive while Orca shows it running or its terminal connected")

    def stop_call(self, agent_id: str) -> dict:
        if agent_id.startswith(DISPATCH_REF_PREFIX):
            command = f"{_cli_word()} orchestration worker-stop --dispatch {shlex.quote(agent_id[len(DISPATCH_REF_PREFIX):])} --json"
            return bash_call(command, f"Stop Orca worker {agent_id}")
        # An open tab is the user's: interrupt its turn by message, never close it
        return self.send_call(agent_id, "stop: end the current task now and report what is done")

    def send_target(self, tool_name: str, tool_input: dict) -> Optional[str]:
        command = tool_input.get("command") if tool_name == "Bash" else None
        found = SEND_COMMAND_PATTERN.search(command) if isinstance(command, str) else None
        return found.group(1) if found else None

    def live_states(self) -> Optional[dict]:
        """orchestration worker-list: read-only and answered outside Orca too; open tabs are not in it"""
        workers = _cli_json(["orchestration", "worker-list", "--json"], time.monotonic() + LIST_BUDGET_SECONDS).get("workers")
        if not isinstance(workers, list):
            return None
        return {f"{DISPATCH_REF_PREFIX}{worker.get('dispatchId')}":
                worker.get("liveness") not in ENDED_STATES and worker.get("state") not in ENDED_STATES
                for worker in workers if isinstance(worker, dict)}

    def ended_refs(self) -> Optional[set]:
        states = self.live_states()
        return None if states is None else {ref for ref, is_alive in states.items() if not is_alive}

    def closed_refs(self) -> Optional[set]:
        """worker-list has no resumable closed state"""
        return None if self.live_states() is None else set()

    def is_running(self, agent_id: str) -> Optional[bool]:
        """worker-list tells alive or ended, not whether a turn runs now"""
        return None

    def session_rows(self) -> Optional[dict]:
        return None

    def end_session(self, agent_id: str) -> bool:
        """Only a supervised worker: a terminal tab may be the user's own, so it is never closed from here"""
        executable = _installed_cli()
        if not executable or not agent_id.startswith(DISPATCH_REF_PREFIX):
            return False
        return _is_success([executable, "orchestration", "worker-stop", "--dispatch",
                            agent_id[len(DISPATCH_REF_PREFIX):], "--json"])

    def is_spawn_call(self, tool_name: str, tool_input: dict) -> bool:
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
        return tool_name == "Bash" and isinstance(command, str) and SPAWN_COMMAND_PATTERN.search(command) is not None

    def resume_schedule_command(self, run_name: str, profile_alias: str, provider: Optional[str], orchestra: str,
                                usage_check: str) -> Optional[str]:
        """Orca scheduled automation: every RESUME_POLL_MINUTES its precheck runs usage_check and the run starts only on
        exit 0; the woken session lifts the pause, checks the lead state again and removes the automation. Only for a
        lead inside an Orca terminal"""
        if not (self.is_caller() and shutil.which(CLI_NAME)):
            return None
        name = f"orchestra-resume-{run_name}"
        run_flag = f"--run {quoted(run_name)}"
        prompt = (f"The usage limit of profile {profile_alias} has reset. You are the lead of orchestra run {run_name}. "
                  f"1. Run {orchestra} lead resume {run_flag} if the dispatch pause is still on, then {orchestra} lead check "
                  f"{run_flag} and follow its answer (continue the ledger). "
                  f"2. Remove this schedule: run orca automations list --json, find the automation named {name} and run "
                  "orca automations remove <its id>. Do both before anything else.")
        return " ".join(["orca automations create", f"--name {quoted(name)}", f'--trigger "*/{RESUME_POLL_MINUTES} * * * *"',
                         f"--provider {quoted(_agent_for(provider or '', {}))}", "--reuse-session",
                         f"--precheck {quoted(usage_check)}", f"--prompt {quoted(prompt)}"])


def _is_success(command: list) -> bool:
    try:
        return subprocess.run(command, capture_output=True, timeout=END_TIMEOUT_SECONDS, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _installed_cli() -> Optional[str]:
    """orca on PATH, else the macOS app's own copy"""
    return shutil.which(CLI_NAME) or (MACOS_CLI if os.path.isfile(MACOS_CLI) else None)


def _cli_word() -> str:
    """The first word of a shell command: the bare name when the shell finds it"""
    return CLI_NAME if shutil.which(CLI_NAME) else quoted(_installed_cli() or CLI_NAME)


def agent_for_provider(provider: str) -> str:
    """Orca agent id of a usage-guard provider with the built-in mapping (no per-install override)"""
    return _agent_for(provider, {})


def _unmapped_route(profile_alias: str) -> Optional[str]:
    """Orca holds one selected account per provider, so a second account is started with its own config folder
    Claude only, and not on Windows (the tab's shell there has no env): otherwise None, never a silent other account
    """
    from .. import usage

    if not profile_alias:
        return ""
    try:
        rows = usage.run_usage_cli(["profiles", "list"]).get("profiles") or []
    except usage.UsageGuardError:
        return None
    named = next((row for row in rows if profile_alias in (row.get("alias"), row.get("default_alias"))), None)
    if named is None:
        return None
    signed_in = [row for row in rows if row.get("provider") == named.get("provider")
                 and (row.get("credential") or {}).get("kind") != "none"]
    if signed_in == [named]:
        return ""
    if named.get("provider") != "claude" or os.name == "nt" or not named.get("path"):
        return None
    folder = Path(named["path"])
    # Naming the default folder would make Claude Code look for another stored sign-in
    return CONFIG_FOLDER_PREFIX + ("" if folder == Path.home() / ".claude" else str(folder))


def _tab_spawn_call(folder: str, model: str, cwd: str, title: str, settings: dict, brief_path: str,
                    effort: Optional[str]) -> dict:
    """Open a Claude tab on that account > wait until it takes input > hand it the task (worker-start --terminal)"""
    launch = ["env", *([f"CLAUDE_CONFIG_DIR={folder}"] if folder else ["-u", "CLAUDE_CONFIG_DIR"]), "claude"]
    if model:
        launch += ["--model", model, *(["--effort", effort] if effort else [])]
    if settings.get(PERMISSIONS_SETTING) == PERMISSIONS_BYPASS:
        launch.append("--dangerously-skip-permissions")
    short_title = shlex.quote(title[:TITLE_MAX_CHARACTERS])
    command_line_interface = _cli_word()
    command = (f"orca_tab=$({command_line_interface} terminal create --worktree {shlex.quote(f'path:{cwd}')} --title {short_title} "
               f"--command {shlex.quote(shlex.join(launch))} --json | sed -n 's/.*\"handle\": *\"\\([^\"]*\\)\".*/\\1/p' | head -n 1) "
               f'&& [ -n "$orca_tab" ] && echo "orca tab $orca_tab" '
               f'&& {command_line_interface} terminal wait --terminal "$orca_tab" --for tui-idle '
               f"--timeout-ms {TAB_READY_TIMEOUT_MILLISECONDS} --json "
               f"&& {command_line_interface} orchestration worker-start --spec-file {shlex.quote(brief_path)} "
               f'--task-title {short_title} --terminal "$orca_tab" --json')
    note = (f"the receipt's dispatchId is the worker: record it with agent register --runtime-ref {DISPATCH_REF_PREFIX}<dispatchId>; "
            "the tab was opened for this worker: worker-stop cannot end it, so close it to stop the worker and when it is done "
            "(`orca terminal close --terminal <handle printed above>`)")
    return bash_call(command, f"Start Orca claude worker on its own account: {title[:TITLE_MAX_CHARACTERS]}", note=note)


def _agent_for(provider: str, settings: dict) -> str:
    """Orca agent id for a provider: runtimes.orca.agents first, then the built-in map, else the provider name itself"""
    overrides = settings.get("agents")
    mapped = overrides.get(provider) if isinstance(overrides, dict) else None
    if isinstance(mapped, str) and mapped:
        return mapped
    return AGENT_BY_PROVIDER.get(provider, provider or "claude")


def _cli_json(arguments: list, deadline: float) -> dict:
    """result of one read-only orca command; {} when the CLI is missing, slow or answers something else
    The resolved path, so Windows finds orca.cmd without a shell
    """
    executable = _installed_cli()
    remaining_seconds = deadline - time.monotonic()
    if executable is None or remaining_seconds <= 0:
        return {}
    try:
        completed = subprocess.run([executable, *arguments], capture_output=True, encoding="utf-8", errors="replace",
                                   timeout=remaining_seconds, check=False)
        answer = json.loads(completed.stdout or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}
    result = answer.get("result") if isinstance(answer, dict) else None
    return result if isinstance(result, dict) else {}


def _normalized(path: str) -> str:
    try:
        return str(Path(path).resolve()) if path else ""
    except OSError:
        return path


RUNTIME = OrcaRuntime()
