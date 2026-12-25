"""Runtime adapter contract: how one agent runtime starts, messages, checks and stops a worker
Every runtime-specific name (tool, environment variable, setting) lives in its adapter; the rest of the package asks the
registry (docs/architecture/rules/no-runtime-name-outside-runtimes.rule). A call is returned for the agent to make
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Optional, Protocol, Union


# Environment (or label) names that carry the run to a worker; the lineage hook reads the same names
SESSION_ENV_RUN = "PROJECTOPS_ORCHESTRA_RUN"
SESSION_ENV_ROLE = "PROJECTOPS_ORCHESTRA_ROLE"
SESSION_ENV_TASK = "PROJECTOPS_ORCHESTRA_TASK"
BASH_TOOL_NAME = "Bash"
# workers.permissions, handed to each adapter as settings["permissions"]: bypass starts a worker that never stops at a
# permission prompt; anything else leaves the runtime's own default
PERMISSIONS_SETTING = "permissions"
PERMISSIONS_BYPASS = "bypass"
PERMISSIONS_RUNTIME_DEFAULT = "runtime-default"
PERMISSION_CHOICES = (PERMISSIONS_BYPASS, PERMISSIONS_RUNTIME_DEFAULT)
# Setup answer that leaves a runtime setting alone
UNSET_WORD = "unset"
# A runtime's own mode or model id: letters, digits and a few separators
IDENTIFIER_PATTERN = re.compile(r"[A-Za-z0-9_./:@-]{1,100}")

# Setting answer checker: answer text > (value, None) or (None, why it is not usable); value None leaves the setting alone
SettingChecker = Callable[[str], tuple]


@dataclass(frozen=True)
class MachineTarget:
    """Another machine a worker starts on: ref is the runtime's id of the machine, start its id of the place the session opens in"""
    ref: str
    start: Optional[str] = None
    effort: Optional[str] = None
    mode: Optional[str] = None


class Runtime(Protocol):
    """name: id used by --runtime
    is_separate_session: the worker outlives the lead's turn (own agent session)
    ends_children_with_session = False
    is_agent_id_assigned_by_dispatch: dispatch gives the worker its orchestra id (it cannot read one of its own before the call returns)
    is_agent_id_runtime_ref: the orchestra id is also the id the runtime's send, status and stop calls take
    caller_agent_id_env: environment variable holding a session's own agent id in this runtime (None: it has none)
    can_hand_to_open_worker: an already open session of this runtime can take a task (handoff_call)
    can_reach_machines: workers can run on another machine; only then are machine arguments passed and the machine members called
    finds_machine_start: a machine with no saved start still works, because the runtime looks the start up at dispatch
    default_settings: runtimes.<name> defaults; setting_answers: setting key > checker for setup --answer runtimes.<name>.<key>
    """
    name: str
    is_separate_session: bool
    is_agent_id_assigned_by_dispatch: bool
    is_agent_id_runtime_ref: bool
    caller_agent_id_env: Optional[str]
    can_hand_to_open_worker: bool
    can_reach_machines: bool
    can_start_from_outside: bool
    finds_machine_start: bool
    default_settings: dict
    setting_answers: dict

    def detect(self) -> bool:
        """This runtime is usable on this machine"""

    def is_caller(self) -> bool:
        """The calling process runs inside this runtime"""

    def can_run(self, provider: str) -> bool:
        """The runtime can run models of this provider (claude, codex, ...)"""

    def can_run_unlimited(self, agent: str) -> bool:
        """The runtime can start this agent (omp, pi) on an unlimited profile's own model id, without any account switch"""

    def report_bridge(self) -> Optional[str]:
        """One brief sentence a worker follows after report or fail so the runtime wakes the lead; None when report is enough"""

    def agent_name_for(self, pick_candidate: dict, profile_alias: str) -> Optional[str]:
        """The runtime's own name for a usage-guard profile, from that profile's pick candidate; None when it has none"""

    def session_model(self, ref: str) -> Optional[str]:
        """The model a running session of this app uses, when the app can say"""
        return None

    def model_name_for(self, model: str, settings: dict) -> str:
        """The model name this runtime's calls take: the short name (opus, sonnet), or the one config maps it to"""

    def spawn_call(self, brief: str, profile: str, model: str, cwd: str, env: dict, title: str, settings: dict,
                   brief_path: str = "", provider: str = "", machine: Optional[MachineTarget] = None,
                   effort: Optional[str] = None) -> dict:
        """Tool call that starts a worker: profile is agent_name_for's answer, model model_name_for's, settings runtimes.<name>
        With a machine, profile and model are that machine's own names; effort: thinking effort id (None: the runtime's default)
        """

    def handoff_call(self, brief_path: str, worker_ref: str, title: str) -> Optional[dict]:
        """Tool call that hands a task to an open session (worker_ref from open_workers); None when the runtime cannot"""

    def open_workers(self, repo_root: str) -> list:
        """Open sessions of this runtime in the repo that are idle and can take a task: [{ref, agent, title}]"""

    def send_call(self, agent_id: str, text: str, machine_ref: Optional[str] = None) -> dict:
        """Tool call that sends text to a running worker"""

    def without_finish_notice(self, call: dict) -> dict:
        """The send call of a worker to the lead: the worker must not be woken when the lead's turn ends"""
        return call

    def wake_command(self, agent_id: str, text: str) -> Optional[list]:
        """Command line a plain process runs to message that agent (no tool calls there). None when it cannot reach it"""

    def status_call(self, agent_id: str, machine_ref: Optional[str] = None) -> dict:
        """Tool call that tells whether the worker is alive"""

    def stop_call(self, agent_id: str, machine_ref: Optional[str] = None) -> dict:
        """Tool call that stops the worker's current run (on another machine it may only ask: the call's note says so)"""

    def machines(self) -> Union[list, str]:
        """Machines this runtime is connected to: [{ref, label, is_online, version, problem, registration}], or why they cannot be read"""

    def own_machine_ref(self) -> Optional[str]:
        """This computer's own id in the runtime"""

    def connect_steps(self, os_name: Optional[str]) -> dict:
        """What a person does on the other machine: {app, install_url, pair_command, pair_hint, wake_hint}"""

    def link_ref(self, link: str) -> Optional[str]:
        """The machine id inside a pairing link; None when the text is not one"""

    def register_machine(self, link: str, label: str) -> Optional[str]:
        """Connect to the machine of a pairing link; None when it went through, else the problem (never the link)"""

    def forget_call(self, ref: str) -> Optional[dict]:
        """Tool call that disconnects the machine; None when it is not connected"""

    def discovery_calls(self, ref: str) -> dict:
        """Read-only tool calls on that machine: {agents: its recent agents, starts: places a session can open in}"""

    def send_target(self, tool_name: str, tool_input: dict) -> Optional[str]:
        """The worker id a tool call of the lead's session sends to, None when the call sends nothing"""
        ...

    def live_states(self) -> Optional[dict]:
        """{worker ref: is it still working} from the runtime's own list; None when it cannot be asked from here"""
        ...

    def ended_refs(self) -> Optional[set]:
        """Worker refs ended for good (archived, exited): nothing brings them back by themselves
        None when it cannot be asked from here; an idle or unanswering worker is never in the set
        """
        ...

    def closed_refs(self) -> Optional[set]:
        """Worker refs whose session is closed but can be resumed (app restart, unloaded when idle); None like ended_refs"""
        ...

    def background_refs(self) -> Optional[set]:
        """Worker refs with a background command still running; None when this runtime cannot say"""

    def is_running(self, agent_id: str) -> Optional[bool]:
        """A turn or background work of the agent runs now; None when this runtime cannot say"""

    def start_session(self, title: str, prompt: str, cwd: str, agent_name: str, model: str, settings: dict) -> tuple:
        """(new agent id, None) or (None, why not), from a plain process; only when can_start_from_outside"""

    def session_rows(self) -> Optional[dict]:
        """{session ref: {folder, parent, is_working}} from the runtime's list; None when it has no such list"""
        ...

    def end_session(self, agent_id: str) -> bool:
        """End a session and what runs under it, from outside; False when this runtime cannot"""
        ...

    def is_spawn_call(self, tool_name: str, tool_input: dict) -> bool:
        """This tool call opens a separate agent session of this runtime (the lineage hook denies it to workers)"""

    def resume_schedule_command(self, run_name: str, profile_alias: str, provider: Optional[str], orchestra: str,
                                usage_check: str) -> Optional[str]:
        """Command line that arms this runtime's scheduler to wake the lead once usage_check (a command that exits 0
        only when the profile may work again) passes; None when the runtime has no scheduler to offer"""


def tool_call(tool: str, tool_input: dict, note: Optional[str] = None) -> dict:
    """{"tool": MCP or built-in tool name, "input": its arguments}, plus an optional note on how to read the answer"""
    call = {"tool": tool, "input": tool_input}
    if note:
        call["note"] = note
    return call


def bash_call(command: str, description: str, note: Optional[str] = None) -> dict:
    """A shell command for the agent's Bash tool (CLI runtimes)"""
    return tool_call(BASH_TOOL_NAME, {"command": command, "description": description}, note=note)


# agent_name_for answer that is not a name: start under this account config folder (empty: the default folder)
CONFIG_FOLDER_PREFIX = "config-folder:"


def agent_names_in(pick_candidate: dict, tool_name: str) -> list:
    """Names of one usage-guard pick candidate's agents for a tool: pick lists them under agents.<tool>"""
    agents = pick_candidate.get("agents") if isinstance(pick_candidate, dict) else None
    names = agents.get(tool_name) if isinstance(agents, dict) else None
    return [name for name in names if isinstance(name, str) and name] if isinstance(names, list) else []


def checked_identifier(text: str) -> tuple:
    """Setting answer for a runtime id (mode, model): unset leaves the setting alone"""
    if text == UNSET_WORD:
        return None, None
    if IDENTIFIER_PATTERN.fullmatch(text):
        return text, None
    return None, f"an id has letters, digits and . _ / : @ - only (or {UNSET_WORD})"
