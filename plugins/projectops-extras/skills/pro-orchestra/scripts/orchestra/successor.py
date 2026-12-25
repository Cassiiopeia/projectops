"""Start a new session for a lead or worker that stopped at its usage limit, on an account usage-guard allows

The new session gets three lines and the path of a file with the rest (a command line is short and shows in `ps`).
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import handoff, ledger, limit_signals, machine, roster, run_rules, runtimes, start_records, store, succession_policy as policy, usage
from .brief import cli_command
from .dispatch_commands import BRIEF_FILE_NAME_TEMPLATE
from .handover_message import successor_message
from .projectops_paths import temp_dir
from .runtimes.base import SESSION_ENV_ROLE, SESSION_ENV_RUN, SESSION_ENV_TASK
from .shell_words import quoted

PROMPT_FILE_NAME = "successor_{who}.md"
LIMIT_REASON = "usage limit"


def choose(effective, agent: roster.AgentRef, only_alias: Optional[str] = None,
           is_lead_seat: bool = False) -> Optional[tuple]:
    """(alias, provider, model, pick candidate) of the best account the succession policy and usage-guard allow, else None
    An account at the handoff point is never chosen, so two nearly empty accounts cannot pass work back and forth
    """
    try:
        profiles, picks = usage.read_status_and_picks(policy.model_names_to_check(effective, None))
    except usage.UsageGuardError:
        return None
    profiles = usage.with_go_models(profiles, picks)
    lead = policy.lead_of(effective, agent.profile, profiles, None)
    ranked = policy.ranked_successors(policy.policy_targets(effective, lead), lead, profiles, effective, True,
                                     effective.get("workers.accounts_allowed"), is_lead_seat)
    if not ranked and policy.when_exhausted_of(effective)[0] == policy.WHEN_EXHAUSTED_DOWNGRADE:
        ranked = policy.ranked_successors(policy.downgrade_targets(effective, lead), lead, profiles, effective, True,
                                     effective.get("workers.accounts_allowed"), is_lead_seat)
    best = next((option for option in ranked if not option.profile.is_estimated
                 and only_alias in (None, option.profile.profile_alias)), None)
    if best is None:
        return None
    model = best.target.model
    candidate = usage.pick_candidate(picks.get(model), best.profile.profile_alias)
    return best.profile.profile_alias, best.profile.provider, model, candidate


def start(run: Path, root, effective, agent: roster.AgentRef, who: str, task: Optional[dict],
          chosen: Optional[tuple] = None, is_lead_stopped: bool = True) -> tuple:
    """(new agent id, account, None) or (None, None, why not); task None means the lead seat
    chosen: an answer of choose already made; is_lead_stopped: False when the old lead still runs (handover ahead of the limit)
    """
    runtime = runtimes.starting_from_outside()
    if runtime is None:
        return None, None, "no app here can open a session from outside"
    chosen = chosen or choose(effective, agent, is_lead_seat=task is None)
    if chosen is None:
        return None, None, "no allowed account has room"
    alias, provider, model, candidate = chosen
    minimum_disk = effective.get("machine.min_free_disk_gb")
    free_disk = machine.free_disk_gb(run)
    if isinstance(minimum_disk, (int, float)) and free_disk is not None and free_disk < minimum_disk:
        return None, None, f"only {free_disk:.1f} GB of disk is free"
    # A worker goes on with its own model, never the lead's
    if task is not None:
        model, problem = _worker_model(effective, task, provider)
        if model is None:
            return None, None, problem
    agent_name = runtime.agent_name_for(_without_bad_agents(candidate), alias)
    if agent_name is None or not runtime.can_run(provider):
        return None, None, f"{runtime.name} cannot run {alias}"
    settings = dict(effective.get(f"runtimes.{runtime.name}") or {})
    settings["permissions"] = effective.get("workers.permissions")
    if task is not None:
        settings["thinking"] = task.get("worker_effort") or effective.get("workers.effort")
        settings["labels"] = {SESSION_ENV_RUN: run.name, SESSION_ENV_ROLE: task.get("owner_role") or "worker",
                              SESSION_ENV_TASK: task["id"]}
    folder = str((task and agent.worktree) or root or Path.cwd())
    path = run / PROMPT_FILE_NAME.format(who=who)
    store.write_text(path, _lead_text(run, alias, provider, model, root, effective, agent, is_lead_stopped) if task is None else _worker_text(run, task, agent, alias))
    why = "stopped at its usage limit" if is_lead_stopped else "is close to its usage limit"
    prompt = (f"A session of orchestra run {run.name} {why} and you take its place.\n"
              f"Read {path} and do what it says, starting with its first command.\n"
              "Do not repeat work that is already done.")
    title = f"orchestra {run.name} {who}"
    if task is not None:
        ledger.mark_interrupted(run, task["id"], {"transcript": agent.transcript, "worktree": agent.worktree})
    agent_id, problem = runtime.start_session(title, prompt, folder, agent_name, runtime.model_name_for(model, settings),
                                              settings)
    if not agent_id:
        return None, None, problem
    start_records.add(run, agent_id, agent_name, alias)
    return agent_id, alias, None


def _worker_model(effective, task: dict, provider: str) -> tuple:
    """(model name, None) of the dispatched worker, held to workers.max_model; (None, why not) when unknown"""
    cap = effective.get("workers.max_model")
    recorded = task.get("worker_model") or task.get("model") or (f"{provider}:{cap}" if cap else None)
    if not recorded:
        return None, "the worker's model is not recorded and workers.max_model is not set"
    recorded_provider, _, name = recorded.rpartition(":")
    if recorded_provider and recorded_provider != provider:
        return None, f"the worker ran {recorded}, which {provider} cannot run"
    return (cap if run_rules.model_limit(effective, name) else name), None


def _without_bad_agents(candidate) -> dict:
    """Providers seen to run another account than their profile are skipped"""
    agents = (candidate or {}).get("agents") or {}
    return {**(candidate or {}), "agents": {tool: [name for name in names if not start_records.is_bad(name)]
                                            for tool, names in agents.items()}}


def _lead_text(run: Path, alias: str, provider: str, model: str, root, effective, old_lead: roster.AgentRef, is_lead_stopped: bool) -> str:
    reason = "its account reached the usage limit" if is_lead_stopped else "its account reached the handoff point"
    message = successor_message(run, reason, alias, model, handoff.write_handoff(run), False, [], root, provider=provider)
    ending = (f"The old lead cannot act: run lead take with --force --reason {quoted(LIMIT_REASON)}." if is_lead_stopped
              else "Run lead take without --force. If it is refused, the lead has already moved on: stop and do nothing else.")
    text = f"{message}\n{ending}\n"
    return text + _transcript_step(effective, alias, limit_signals.transcript_of(old_lead, root))


def _transcript_step(effective, alias: str, transcript: Optional[Path]) -> str:
    """Reading the old conversation sends it to the new account's vendor, so only accounts the user listed get its path"""
    if transcript is None or alias not in (effective.get("lead.transcript_for") or []):
        return ""
    return (f"\nThe old lead may not have written everything down. After taking over, read the end of its transcript: "
            f"tail -c 200000 {quoted(str(transcript))}\n"
            "For each decision, promise, watched thing or open question that the handoff does not have, record it with "
            "lead note and start the text with: From the transcript, not confirmed: \n"
            "Do nothing else on that ground alone, and copy no secrets or personal data.\n")


def _worker_text(run: Path, task: dict, agent: roster.AgentRef, alias: str) -> str:
    brief = temp_dir("orchestra") / BRIEF_FILE_NAME_TEMPLATE.format(run_id=run.name, task_id=task["id"])
    original = brief.read_text(encoding="utf-8") if brief.is_file() else f"Task {task['id']}: {task.get('title')}"
    where = f"Its worktree is {agent.worktree}: look at git status and git log there first." if agent.worktree else (
        "Look at git status and git log first: part of the work may already be there.")
    return (f"The worker of task {task['id']} stopped at its usage limit; you take the task over on profile {alias}. {where}\n"
            f"First command: {cli_command()} claim {task['id']} --run {quoted(run.name)} --role {task.get('owner_role')} "
            "with your own --agent-id and --session.\nThe task as it was given:\n\n"
            f"{original}\n")
