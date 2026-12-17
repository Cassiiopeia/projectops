"""The accounts a run may use: a hard limit kept in run.json, over every place that chooses or records an account
Set by init --accounts or the accounts command; it narrows workers.accounts_allowed and never widens it
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional, Union

from . import store, usage
from .refusal import Refusal

RUN_KEY = "accounts"
# Stands in the list when the run and the config share no account: nothing matches it
NONE_LEFT = "(none)"
# provider > (environment variables that show this process runs in it, variable naming its folder, default folder)
SESSION_SIGNS = {
    "claude": (("CLAUDECODE", "CLAUDE_CODE_SESSION_ID"), "CLAUDE_CONFIG_DIR", ".claude"),
    "codex": (("CODEX_SESSION_ID", "CODEX_THREAD_ID"), "CODEX_HOME", ".codex"),
}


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
        kept = [name for name in names if not configured or name in configured]
        effective.values.setdefault("workers", {})["accounts_allowed"] = kept or [NONE_LEFT]
    return effective


def allowed(effective) -> list:
    return effective.get("workers.accounts_allowed") or []


def refusal(effective, alias: Optional[str]) -> Optional[Refusal]:
    """account_not_allowed when a limit is in force and the account is outside it or not known"""
    limit = allowed(effective)
    if limit and alias not in limit:
        return Refusal("account_not_allowed", {"account": alias or "unknown", "accounts": limit})
    return None


def resolve_names(names: list) -> Union[list, Refusal]:
    """Aliases or default aliases as usage-guard knows them > the aliases"""
    try:
        rows = usage.run_usage_cli(["profiles", "list"]).get("profiles") or []
    except usage.UsageGuardError as error:
        return Refusal(error.code, {"detail": error.detail})
    by_name = {row[key]: row["alias"] for row in rows for key in ("alias", "default_alias") if row.get(key)}
    unknown = [name for name in names if name not in by_name]
    if unknown or not names:
        return Refusal("unknown_profile", {"profile": ", ".join(unknown), "known": sorted({row["alias"] for row in rows})})
    return list(dict.fromkeys(by_name[name] for name in names))


def own() -> Optional[str]:
    """The account this process really runs on, from its environment; None when that cannot be told"""
    for provider, (signs, folder_variable, default_folder) in SESSION_SIGNS.items():
        if not any(os.environ.get(name) for name in signs):
            continue
        folder = os.environ.get(folder_variable) or str(Path.home() / default_folder)
        try:
            return usage.run_usage_cli(["profiles", "current", "--provider", provider, "--folder", folder]).get("alias")
        except usage.UsageGuardError:
            return None
    return None
