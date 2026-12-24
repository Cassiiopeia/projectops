"""pro-usage-guard wrapper: profile usage rows (status) and the go / stop answer per model (pick)
Both run usage_cli.py as a subprocess and read its JSON; the answers are never cached here
"""
from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional, Sequence

from .projectops_paths import projectops_home

# Optional override for tests and trials (path to a usage_cli.py); when set it is the only place looked at
USAGE_CLI_PATH_ENV = "PRO_ORCHESTRA_USAGE_CLI"
USAGE_CLI_FILE_NAME = "usage_cli.py"
USAGE_GUARD_SKILL_FOLDER = "pro-usage-guard"
# Seconds a usage_cli call may take (it reads every profile's usage over the network)
USAGE_CLI_TIMEOUT_SECONDS = 30
# Language for usage_cli text: only the JSON is read here
USAGE_CLI_LANGUAGE = "en"
# usage-guard status of a profile whose windows can be trusted
STATUS_OK = "ok"
# Window that decides routing and the lead handoff
FIVE_HOUR_WINDOW_NAME = "five_hour"
# Codes of UsageGuardError (they are also the JSON codes of the answers)
CODE_USAGE_GUARD_MISSING = "usage_guard_missing"
CODE_USAGE_GUARD_FAILED = "usage_guard_failed"


class UsageGuardError(Exception):
    """pro-usage-guard cannot answer: code is usage_guard_missing (not installed) or usage_guard_failed (ran, no usable answer)"""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class WindowUsage:
    """One usage window of a profile: name (five_hour, seven_day, weekly:<model>), used share, minutes to its reset"""
    name: str
    used_percent: Optional[float]
    resets_in_minutes: Optional[int]
    scope: Optional[str] = None  # account | model


@dataclass(frozen=True)
class ProfileUsage:
    """One profile as usage-guard status reads it
    go_models: model names (the part after the colon) that pick answered go for; empty until with_go_models fills it
    """
    profile_alias: str
    provider: str
    status: str
    windows: tuple = ()
    is_estimated: bool = False
    go_models: frozenset = frozenset()
    plan: Optional[str] = None

    @property
    def is_usable(self) -> bool:
        """Windows can be trusted: read live, or estimated from the last good reading"""
        return self.status == STATUS_OK or self.is_estimated

    @property
    def five_hour(self) -> Optional[WindowUsage]:
        return self.window(FIVE_HOUR_WINDOW_NAME)

    def window(self, name: str) -> Optional[WindowUsage]:
        return next((window for window in self.windows if window.name == name), None)

    def is_go_for(self, model_name: str) -> bool:
        return model_name in self.go_models


# Calls

def status() -> list:
    """Every profile usage-guard knows, with its windows (list of ProfileUsage)"""
    answer = run_usage_cli(["status"])
    rows = answer.get("rows")
    if not isinstance(rows, list):
        raise UsageGuardError(CODE_USAGE_GUARD_FAILED, "usage-guard status answered without a rows list")
    return [profile for profile in (_profile_usage_from_row(row) for row in rows) if profile is not None]


def pick(model_name: Optional[str]) -> dict:
    """usage-guard pick for one model name (claude:sonnet > sonnet), the raw JSON answer
    An answer without a candidates list (an error answer, not a stop) raises usage_guard_failed
    """
    arguments = ["pick"]
    if model_name:
        arguments += ["--model", model_name]
    answer = run_usage_cli(arguments)
    _candidate_aliases(answer, model_name)
    return answer


def check(profile_alias: str) -> dict:
    """usage-guard check of one profile: {verdict: go | stop | unknown, blocking, free_at, ...}"""
    answer = run_usage_cli(["check", "--profile", profile_alias])
    if "verdict" not in answer:
        raise UsageGuardError(CODE_USAGE_GUARD_FAILED, "usage-guard check answered without a verdict")
    return answer


def read_status_and_picks(model_names: Iterable[str]) -> tuple:
    """(profiles from status, {model name: pick answer}) with status and every distinct pick running at the same time
    Each is its own usage_cli process; usage-guard writes its state files atomically, so they do not collide
    """
    distinct_names = sorted(set(model_names))
    with ThreadPoolExecutor(max_workers=len(distinct_names) + 1) as executor:
        status_future = executor.submit(status)
        pick_futures = {model_name: executor.submit(pick, model_name) for model_name in distinct_names}
        return status_future.result(), {model_name: future.result() for model_name, future in pick_futures.items()}


def status_with_go(model_names: Iterable[str]) -> list:
    """status plus one pick per distinct model name > profiles that know which of those models they are go for"""
    return with_go_models(*read_status_and_picks(model_names))


def with_go_models(profiles: Sequence[ProfileUsage], pick_answers: dict) -> list:
    """Copies of profiles whose go_models are the models whose pick answer lists the profile as a candidate"""
    aliases_by_model = {model_name: _candidate_aliases(answer, model_name) for model_name, answer in pick_answers.items()}
    return [dataclasses.replace(profile, go_models=frozenset(
        model_name for model_name, aliases in aliases_by_model.items() if profile.profile_alias in aliases))
        for profile in profiles]


def pick_candidate(pick_answer, profile_alias: str) -> dict:
    """The candidate row of one profile in a pick answer (alias, headroom_percent, agents, ...); {} when it is not listed"""
    candidates = pick_answer.get("candidates") if isinstance(pick_answer, dict) else None
    return next((candidate for candidate in candidates or []
                 if isinstance(candidate, dict) and candidate.get("alias") == profile_alias), {})


# Running usage_cli

def run_usage_cli(arguments: Sequence[str]) -> dict:
    """usage_cli.py <arguments> --lang en > its JSON answer; a missing CLI, a timeout or a non-JSON output raises UsageGuardError"""
    cli_path = find_usage_cli()
    if cli_path is None:
        raise UsageGuardError(CODE_USAGE_GUARD_MISSING, "usage_cli.py of pro-usage-guard was not found")
    command = [sys.executable, str(cli_path), *arguments, "--lang", USAGE_CLI_LANGUAGE]
    try:
        completed = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                                   timeout=USAGE_CLI_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise UsageGuardError(CODE_USAGE_GUARD_FAILED, f"usage_cli.py took longer than {USAGE_CLI_TIMEOUT_SECONDS}s") from error
    except OSError as error:
        raise UsageGuardError(CODE_USAGE_GUARD_FAILED, f"usage_cli.py could not start: {error}") from error
    return _json_answer(completed)


def find_usage_cli() -> Optional[Path]:
    """usage_cli.py: the override, else the sibling skill folder of this plugin, else the local tool copy"""
    override = os.environ.get(USAGE_CLI_PATH_ENV)
    if override:
        path = Path(override).expanduser()
        return path if path.is_file() else None
    for scripts_folder in _usage_guard_script_folders():
        candidate = scripts_folder / USAGE_CLI_FILE_NAME
        if candidate.is_file():
            return candidate
    return None


def _usage_guard_script_folders() -> list:
    """Same places as the usage-guard hook: plugin layout (skills/pro-usage-guard/scripts next to this skill), then tools/"""
    skills_folder = Path(__file__).resolve().parents[3]
    return [skills_folder / USAGE_GUARD_SKILL_FOLDER / "scripts",
            projectops_home() / "tools" / USAGE_GUARD_SKILL_FOLDER / "scripts"]


def _json_answer(completed: subprocess.CompletedProcess) -> dict:
    try:
        answer = json.loads(completed.stdout or "")
    except ValueError as error:
        stderr_excerpt = (completed.stderr or "").strip()[:200]
        raise UsageGuardError(CODE_USAGE_GUARD_FAILED,
                              f"usage_cli.py printed no JSON (exit {completed.returncode}): {stderr_excerpt}") from error
    if not isinstance(answer, dict):
        raise UsageGuardError(CODE_USAGE_GUARD_FAILED, "usage_cli.py printed JSON that is not an object")
    return answer


# Reading answers

def _profile_usage_from_row(row) -> Optional[ProfileUsage]:
    """A status row > ProfileUsage; a row without a profile alias is skipped"""
    if not isinstance(row, dict) or not isinstance(row.get("profile_alias"), str) or not row["profile_alias"]:
        return None
    windows = row.get("windows") if isinstance(row.get("windows"), list) else []
    return ProfileUsage(
        profile_alias=row["profile_alias"],
        provider=str(row.get("provider") or ""),
        status=str(row.get("status") or ""),
        windows=tuple(window for window in (_window_usage_from_entry(entry) for entry in windows) if window),
        is_estimated=bool(row.get("estimated") or row.get("stale")),
        plan=row.get("plan") if isinstance(row.get("plan"), str) else None)


def _window_usage_from_entry(entry) -> Optional[WindowUsage]:
    if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
        return None
    return WindowUsage(name=entry["name"], used_percent=_number_or_none(entry.get("used_percent")),
                       resets_in_minutes=_number_or_none(entry.get("resets_in_minutes")), scope=entry.get("scope"))


def _number_or_none(value) -> Optional[float]:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _candidate_aliases(pick_answer, model_name: Optional[str]) -> set:
    """Aliases pick listed as go; an answer without a candidates list raises (a stop still has an empty list)"""
    candidates = pick_answer.get("candidates") if isinstance(pick_answer, dict) else None
    if not isinstance(candidates, list):
        code = pick_answer.get("code") if isinstance(pick_answer, dict) else None
        raise UsageGuardError(CODE_USAGE_GUARD_FAILED,
                              f"usage-guard pick for {model_name or 'any model'} answered without a candidates list (code {code})")
    return {candidate["alias"] for candidate in candidates if isinstance(candidate, dict) and "alias" in candidate}
