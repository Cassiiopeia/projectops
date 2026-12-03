"""GitHub Copilot premium-request usage with the GitHub CLI login (hosts.yml) or a token variable
Ported to Python with changes from Paseo (Apache-2.0) plugins/copilot-usage-source/server/usage.ts and hosts-yml.ts.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from .. import snapshot as shape
from . import base

ID = "copilot"
LABEL = "GitHub Copilot"
USAGE_URL = "https://api.github.com/copilot_internal/user"
TOKEN_ENV_NAMES = ("COPILOT_TOKEN", "GITHUB_TOKEN", "GITHUB_PAT")
HEADERS = {"Accept": "application/json", "Editor-Version": "vscode/1.96.2",
           "Editor-Plugin-Version": "copilot-chat/0.26.7", "User-Agent": "GitHubCopilotChat/0.26.7",
           "X-Github-Api-Version": "2025-04-01"}
HOST_KEY = "github.com"
OAUTH_TOKEN_LINE = re.compile(r"^\s+oauth_token:\s*['\"]?([^'\"\s#]+)")


def _hosts_files() -> list[Path]:
    files = []
    if os.environ.get("APPDATA"):
        files.append(Path(os.environ["APPDATA"]) / "GitHub CLI" / "hosts.yml")
    files.append(base.home() / ".config" / "gh" / "hosts.yml")
    return files


def discover() -> list[shape.ProfileRef]:
    env_profiles = base.env_token_profiles(ID, TOKEN_ENV_NAMES)
    if env_profiles:
        return env_profiles
    for hosts_file in _hosts_files():
        if _token_from_hosts(hosts_file):
            return [profile_for_path(hosts_file)]
    return []


def profile_for_path(path, source: str = "auto", note: str | None = None) -> shape.ProfileRef:
    return base.single_profile(ID, path, Path(path).expanduser().parent.name, source=source, note=note)


def _token_from_hosts(path: Path) -> str | None:
    """oauth_token under the github.com key of the gh hosts.yml (gh may keep it in the keyring instead)"""
    try:
        lines = Path(path).expanduser().read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    in_host = False
    for line in lines:
        if line and not line[0].isspace():
            in_host = line.split(":", 1)[0].strip().strip("'\"") == HOST_KEY
            continue
        match = OAUTH_TOKEN_LINE.match(line) if in_host else None
        if match:
            return match.group(1)
    return None


def _read_token(ref: shape.ProfileRef) -> str | None:
    if base.is_env_profile(ref, TOKEN_ENV_NAMES):
        return base.env_value(ref.note)
    return _token_from_hosts(Path(ref.path)) if ref.path else None


def locate_credential(ref: shape.ProfileRef) -> shape.CredentialRef:
    if base.is_env_profile(ref, TOKEN_ENV_NAMES):
        return shape.CredentialRef("env", ref.note)
    return shape.CredentialRef("file", ref.path) if ref.path and _token_from_hosts(Path(ref.path)) else shape.CredentialRef("none")


def fetch(ref: shape.ProfileRef, alias: str) -> shape.UsageSnapshot:
    token = _read_token(ref)
    if not token:
        return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "sign_in", tool=LABEL, command="gh auth login")
    answer = base.http_request(USAGE_URL, {**HEADERS, "Authorization": f"token {token}"})
    if answer.status != 200:
        return base.classify_http_failure(ref, alias, answer, LABEL, "gh auth login")
    return parse_usage(ref, alias, answer.json())


def parse_usage(ref: shape.ProfileRef, alias: str, data) -> shape.UsageSnapshot:
    if not isinstance(data, dict):
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse", detail="body is not a JSON object")
    plan = str(data.get("copilot_plan") or "").strip() or None
    premium = base.as_dict(base.as_dict(data.get("quota_snapshots")).get("premium_interactions"))
    resets_at = shape.parse_time(data.get("quota_reset_date_utc") or data.get("quota_reset_date"))
    if premium.get("unlimited") is True:
        return shape.UsageSnapshot(ID, alias, ref.path, plan=plan, extra_usage={"premium_requests": "unlimited"})
    remaining = shape.to_percent(premium.get("percent_remaining"))
    if remaining is None:
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse",
                            detail="no quota_snapshots.premium_interactions", plan=plan)
    window = shape.Window("premium_requests", shape.to_percent(100 - remaining), resets_at, "premium requests (monthly)")
    extra = None
    if isinstance(premium.get("remaining"), (int, float)) and isinstance(premium.get("entitlement"), (int, float)):
        extra = {"premium_remaining": max(0, premium["remaining"]), "premium_entitlement": premium["entitlement"]}
    return shape.UsageSnapshot(ID, alias, ref.path, plan=plan, windows=[window], extra_usage=extra)
