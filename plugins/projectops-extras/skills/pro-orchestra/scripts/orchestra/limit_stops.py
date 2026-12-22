"""Tasks that stand because an account hit its usage limit: which can be handed out again now

The ledger carries the mark (limit_stop), so a limit is never taken for a crash. usage-guard decides when the account is free.
"""
from __future__ import annotations

from pathlib import Path

from . import ledger, statuses, usage

PERCENT_FULL = 100


def rows(run: Path) -> list:
    """[{task_id, profile, resets_at, is_free}] of interrupted tasks stopped by a limit; is_free None when usage cannot be read"""
    marked = [task for task in ledger.list_tasks(run)
              if task.get("limit_stop") and task.get("status") == statuses.STATUS_INTERRUPTED]
    if not marked:
        return []
    free = _free_aliases()
    return [{"task_id": task["id"], "profile": task["limit_stop"]["profile"], "resets_at": task["limit_stop"]["resets_at"],
             "is_free": None if free is None else task["limit_stop"]["profile"] in free} for task in marked]


def _free_aliases():
    """Aliases usage-guard answers go for whose windows are not full; None when it cannot say"""
    try:
        go = usage.pick(None)
        profiles = usage.status()
    except usage.UsageGuardError:
        return None
    full = {profile.profile_alias for profile in profiles
            if any(window.used_percent is not None and window.used_percent >= PERCENT_FULL and window.scope != "model"
                   for window in profile.windows)}
    return {candidate.get("alias") for candidate in go["candidates"] if isinstance(candidate, dict)} - full


def next_step(marked: list) -> str:
    free = [row for row in marked if row["is_free"]]
    held = [row["task_id"] for row in marked if not row["is_free"]]
    steps = [f"orchestra_cli.py dispatch {row['task_id']} --profile {row['profile']}" for row in free]
    if held:
        steps.append(f"{', '.join(held)}: stopped by a usage limit and the account is not free yet; run reap again after the reset "
                     "(usage-guard wait --profile <alias>)")
    return "; ".join(steps)
