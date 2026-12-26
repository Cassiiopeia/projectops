"""A free unlimited seat beats a sub-agent: a short worker task goes to the caller's own session app instead
Only in workers.mode auto, with no preferred runtime and no assign entry that names accounts; agent or model missing, or no seat free: as before
"""
from __future__ import annotations

import shutil
from typing import Callable, Optional

from . import agent_folders, router, run_rules, runtimes, unlimited
from .defaults import WORKER_MODE_AUTO
from .run_context import RunContext


def find(context: RunContext, kind: str, take_seat: Callable[[unlimited.UnlimitedProfile], Optional[str]]) -> Optional[tuple]:
    """(runtime, choice, route) for the task, or None; take_seat(profile) says why its seat is not to be had"""
    effective = context.effective
    mode = effective.get("workers.mode") or WORKER_MODE_AUTO
    runtime = runtimes.caller_runtime()
    if (mode != WORKER_MODE_AUTO or effective.get("runtimes.preferred") or effective.assignments.problems
            or runtime is None or not runtime.is_separate_session or not runtime.detect()):
        return None
    entries = [effective.assignments.resolve(kind, role) for role in ("worker", "subagent")]
    if any(entry.use for entry in entries):
        return None
    present = {model for row in agent_folders.detect() for model in row["models"]}

    def why_not(profile) -> Optional[str]:
        # An automatic pick must not start a tab that cannot run: the agent and its model have to be on this computer
        if not shutil.which(profile.agent) or profile.model not in present:
            return "agent or model not on this computer"
        # A model workers.max_model would refuse must not take work a sub-agent can do
        return "workers.max_model" if run_rules.model_limit(effective, profile.model) else take_seat(profile)

    choice, _skipped = router.choose_unlimited(effective, kind, entries[0].max_tier, runtime.can_run_unlimited, why_not)
    if choice is None:
        return None
    reason = (f"{kind} ({choice.tier} tier): a seat of {choice.profile} is free, so a worker runs there in its own "
              f"{runtime.name} session instead of a sub-agent and spends no subscription quota")
    return runtime, choice, router.Route(router.MODE_SESSION, reason)
