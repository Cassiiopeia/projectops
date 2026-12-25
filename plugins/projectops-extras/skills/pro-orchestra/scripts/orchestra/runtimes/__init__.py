"""Runtime registry: runtime name > adapter (one module per runtime, same Runtime contract)
A new runtime is one adapter module plus one entry in _REGISTERED; nothing outside this folder names a runtime
"""
from __future__ import annotations

import copy
import os
from typing import Optional

from . import claude_code, orca, paseo
from .account_signs import session_account
from .base import Runtime
from .claude_code import SESSION_ID_ENV

# Order is the preference when no runtime is named: in-process first, then separate sessions
_REGISTERED = (claude_code.RUNTIME, paseo.RUNTIME, orca.RUNTIME)
RUNTIMES = {runtime.name: runtime for runtime in _REGISTERED}
# Prefix of a runtime setting key and of its setup answer id: runtimes.<name>.<key>
SETTINGS_KEY_PREFIX = "runtimes"
# Codex and omp set these in their shells: the same id their hooks receive as the session id
CODEX_SESSION_ID_ENV = "CODEX_SESSION_ID"
PI_SESSION_ID_ENV = "PI_SESSION_ID"
# Codex sets this thread id in some shells without CODEX_SESSION_ID: it only tells the caller apart (device locks), it never binds a session
CODEX_THREAD_ID_ENV = "CODEX_THREAD_ID"
# 다른 셸에서 상속된 세션 ID로 무관한 프로세스를 종료하지 않도록 기존 두 변수만 허용한다.
PROCESS_ID_ENVS = (paseo.AGENT_ID_ENV, CODEX_SESSION_ID_ENV)
# Session id variables of the agent tools a worker can be, first set wins (a tool's shell may inherit another's variable)
SESSION_ID_ENVS = (CODEX_SESSION_ID_ENV, PI_SESSION_ID_ENV, SESSION_ID_ENV)


def get(name: str) -> Optional[Runtime]:
    return RUNTIMES.get(name)


def names() -> list:
    return list(RUNTIMES)


def profile_refusal_next_steps() -> dict:
    """{refusal code: what to do} of runtimes that name their own refusal for a profile they cannot start"""
    return {runtime.profile_refusal_code: runtime.profile_refusal_next
            for runtime in _REGISTERED if getattr(runtime, "profile_refusal_code", None)}


def session_runtime_names() -> list:
    """Runtimes that give a worker its own agent session"""
    return [runtime.name for runtime in _REGISTERED if runtime.is_separate_session]


def detected() -> list:
    """Runtimes usable on this machine, in registry order"""
    return [runtime for runtime in _REGISTERED if runtime.detect()]


def starting_from_outside() -> Optional[Runtime]:
    """A runtime usable here that can open a session from a plain process"""
    return next((runtime for runtime in _REGISTERED if runtime.can_start_from_outside and runtime.detect()), None)


def reaching_machines() -> list:
    """Runtimes that can run a worker on another machine, set up here or not"""
    return [runtime for runtime in _REGISTERED if runtime.can_reach_machines]


def send_target(tool_name: str, tool_input: dict) -> Optional[str]:
    """The worker a tool call sends to, in any registered runtime"""
    targets = (runtime.send_target(tool_name, tool_input) for runtime in _REGISTERED)
    return next((target for target in targets if target), None)


def wake_command(runtime_name: str, agent_id: str, text: str) -> Optional[list]:
    """Command line that messages that agent from a plain process, or None"""
    runtime = RUNTIMES.get(runtime_name)
    return runtime.wake_command(agent_id, text) if runtime else None


def limit_in_transcript(path) -> bool:
    """The session's transcript ends at a usage-limit error"""
    return claude_code.limit_in_transcript(path)


# Calling process

def caller_runtime() -> Optional[Runtime]:
    """The runtime the calling session runs in: a separate-session runtime that sets an agent id first, else in-process"""
    session_runtimes = [runtime for runtime in _REGISTERED if runtime.is_separate_session and runtime.is_caller()]
    if session_runtimes:
        return session_runtimes[0]
    return next((runtime for runtime in _REGISTERED if runtime.is_caller()), None)


def resume_schedule_command(run_name: str, profile_alias: str, provider: Optional[str], orchestra: str,
                            usage_check: str) -> Optional[str]:
    """The calling runtime's scheduler command that wakes the lead after the usage reset, or None"""
    runtime = caller_runtime()
    return runtime.resume_schedule_command(run_name, profile_alias, provider, orchestra, usage_check) if runtime else None


def caller_runtime_agent_id() -> Optional[str]:
    """The agent id the caller's runtime sets for it; None when the runtime sets none"""
    runtime = caller_runtime()
    return (os.environ.get(runtime.caller_agent_id_env) or None) if runtime and runtime.caller_agent_id_env else None


def caller_agent_id() -> Optional[str]:
    """The caller's agent id in its runtime, else its Claude Code session id"""
    return caller_runtime_agent_id() or caller_session_id()


def caller_session_id() -> Optional[str]:
    return next((os.environ[name] for name in SESSION_ID_ENVS if os.environ.get(name)), None)


def session_id_reference() -> str:
    """Shell reference to the session id, quoted: "${A:-$B}" over SESSION_ID_ENVS"""
    reference = f"${SESSION_ID_ENVS[-1]}"
    for name in reversed(SESSION_ID_ENVS[:-1]):
        reference = f"${{{name}:-{reference}}}"
    return f'"{reference}"'


def caller_id_env_names() -> tuple:
    """Every environment variable that can hold the caller's id: agent id variables of the runtimes, session id variables"""
    return (*agent_id_env_names(), *SESSION_ID_ENVS, CODEX_THREAD_ID_ENV)


def session_id_env_text() -> str:
    """Help text naming the session id variables: $A or $B"""
    return " or ".join(f"${name}" for name in SESSION_ID_ENVS)


def agent_id_env_names() -> list:
    """Environment variables that hold a session's own agent id, in registry order"""
    return [runtime.caller_agent_id_env for runtime in _REGISTERED if runtime.caller_agent_id_env]


# Hook

def is_session_spawn(tool_name: str, tool_input: dict) -> bool:
    """The tool call opens a separate agent session in some runtime"""
    return any(runtime.is_separate_session and runtime.is_spawn_call(tool_name, tool_input) for runtime in _REGISTERED)


# Settings

def default_settings() -> dict:
    """runtimes.<name> defaults of every runtime that has settings"""
    return {runtime.name: copy.deepcopy(runtime.default_settings) for runtime in _REGISTERED if runtime.default_settings}


def setting_answer_ids() -> dict:
    """Setup answer id (runtimes.<name>.<key>) > checker"""
    return {f"{SETTINGS_KEY_PREFIX}.{runtime.name}.{key}": checker
            for runtime in _REGISTERED for key, checker in runtime.setting_answers.items()}
