"""The accounts a run may use: a hard limit kept in run.json, over every place that chooses or records an account
Set by init --accounts or the accounts command; it narrows workers.accounts_allowed and never widens it
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional, Union

from . import machines, runtimes, store, usage
from .refusal import Refusal

RUN_KEY = "accounts"
# Stands in the list when the run and the config share no account: nothing matches it
NONE_LEFT = "(none)"
# Entry that allows work on a saved machine, whose accounts cannot be read from here
MACHINE_PREFIX = "machine:"
def of_run(run: Path) -> list:
    names = store.read_json(Path(run) / store.RUN_FILE_NAME, {}).get(RUN_KEY)
    return [name for name in names if isinstance(name, str)] if isinstance(names, list) else []


def save(run: Path, names: list) -> None:
    """An empty list removes the limit"""
    path = Path(run) / store.RUN_FILE_NAME
    with store.locked(path):
        meta = store.read_json(path, {})
        meta.pop(RUN_KEY, None)
        if names:
            meta[RUN_KEY] = list(names)
        store.write_json(path, meta)


def apply(effective, run: Path):
    """The run's limit becomes workers.accounts_allowed, inside what the config already allows"""
    names = of_run(run)
    if names:
        configured = effective.get("workers.accounts_allowed")
        kept = [name for name in names if name.startswith(MACHINE_PREFIX) or not configured or name in configured]
        effective.values.setdefault("workers", {})["accounts_allowed"] = kept or [NONE_LEFT]
    return effective


def allowed(effective) -> list:
    return effective.get("workers.accounts_allowed") or []


def is_machine_allowed(effective, machine: str) -> bool:
    """True when no limit is in force or the machine was allowed by name"""
    limit = allowed(effective)
    return not limit or MACHINE_PREFIX + machine in limit


def refusal(effective, alias: Optional[str]) -> Optional[Refusal]:
    """account_not_allowed when a limit is in force and the account is outside it or not known"""
    limit = allowed(effective)
    if limit and alias not in limit:
        return Refusal("account_not_allowed", {"account": alias or "unknown", "accounts": limit})
    return None


def resolve_names(names: list) -> Union[list, Refusal]:
    """Aliases or default aliases as usage-guard knows them > the aliases; a saved machine's name > machine:<name>"""
    try:
        rows = usage.run_usage_cli(["profiles", "list"]).get("profiles") or []
    except usage.UsageGuardError as error:
        return Refusal(error.code, {"detail": error.detail})
    by_name = {row[key]: row["alias"] for row in rows for key in ("alias", "default_alias") if row.get(key)}
    for machine in machines.saved():
        by_name.setdefault(machine, MACHINE_PREFIX + machine)
        by_name[MACHINE_PREFIX + machine] = MACHINE_PREFIX + machine
    unknown = [name for name in names if name not in by_name]
    if unknown or not names:
        return Refusal("unknown_account", {"account": ", ".join(unknown) or "(none)", "known": sorted({row["alias"] for row in rows})})
    return list(dict.fromkeys(by_name[name] for name in names))


def own() -> Optional[str]:
    """The account this process really runs on, from its environment; None when that cannot be told"""
    session = runtimes.session_account()
    if session is None:
        return None
    try:
        return usage.run_usage_cli(["profiles", "current", "--provider", session[0], "--folder", session[1]]).get("alias")
    except usage.UsageGuardError:
        return None
