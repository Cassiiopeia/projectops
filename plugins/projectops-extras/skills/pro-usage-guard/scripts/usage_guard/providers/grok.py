"""Grok CLI credit usage (~/.grok/auth.json or GROK_API_KEY / GROK_TOKEN)
Ported to Python with changes from Paseo (Apache-2.0) plugins/grok-usage-source/server/usage.ts.
"""
from __future__ import annotations

from pathlib import Path

from .. import snapshot as shape
from . import base

ID = "grok"
LABEL = "Grok CLI"
# Without format=credits, unified-billing accounts get a zeroed legacy shape
USAGE_URL = "https://cli-chat-proxy.grok.com/v1/billing?format=credits"
TOKEN_ENV_NAMES = ("GROK_API_KEY", "GROK_TOKEN")
AUTH_HOST_PREFIX = "https://auth.x.ai::"
PERIOD_WINDOWS = {"USAGE_PERIOD_TYPE_WEEKLY": (shape.WINDOW_SEVEN_DAY, "weekly"),
                  "USAGE_PERIOD_TYPE_MONTHLY": ("monthly", "monthly")}


def _auth_file() -> Path:
    return base.home() / ".grok" / "auth.json"


def discover() -> list[shape.ProfileRef]:
    env_profiles = base.env_token_profiles(ID, TOKEN_ENV_NAMES)
    if env_profiles:
        return env_profiles
    return [profile_for_path(_auth_file())] if token_from_auth(base.read_json_file(_auth_file())) else []


def profile_for_path(path, source: str = "auto", note: str | None = None) -> shape.ProfileRef:
    return base.single_profile(ID, path, Path(path).expanduser().parent.name, source=source, note=note)


def token_from_auth(auth) -> str | None:
    """Top-level access_token, else the nested "key" of an auth.x.ai entry (any entry as a fallback)"""
    auth = base.as_dict(auth)
    if isinstance(auth.get("access_token"), str) and auth["access_token"]:
        return auth["access_token"]
    entries = list(auth.items())
    preferred = [entry for entry in entries if entry[0].startswith(AUTH_HOST_PREFIX)] or entries
    for _key, value in preferred:
        nested = base.as_dict(value).get("key")
        if isinstance(nested, str) and nested:
            return nested
    return None


def locate_credential(ref: shape.ProfileRef) -> shape.CredentialRef:
    if base.is_env_profile(ref, TOKEN_ENV_NAMES):
        return shape.CredentialRef("env", ref.note)
    return shape.CredentialRef("file", ref.path) if ref.path and Path(ref.path).is_file() else shape.CredentialRef("none")


def fetch(ref: shape.ProfileRef, alias: str) -> shape.UsageSnapshot:
    token = base.env_value(ref.note) if base.is_env_profile(ref, TOKEN_ENV_NAMES) else token_from_auth(base.read_json_file(ref.path or ""))
    if not token:
        return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "sign_in", tool=LABEL, command="grok")
    answer = base.http_request(USAGE_URL, {"Authorization": f"Bearer {token}", "X-XAI-Token-Auth": "xai-grok-cli",
                                           "Accept": "application/json"})
    if answer.status != 200:
        return base.classify_http_failure(ref, alias, answer, LABEL, "grok")
    return parse_usage(ref, alias, answer.json())


def parse_usage(ref: shape.ProfileRef, alias: str, data) -> shape.UsageSnapshot:
    if not isinstance(data, dict):
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse", detail="body is not a JSON object")
    config = base.as_dict(data.get("config"))
    percent = shape.to_percent(config.get("creditUsagePercent"))
    limit = base.as_dict(config.get("monthlyLimit")).get("val")
    used = base.as_dict(config.get("used")).get("val", base.as_dict(data.get("usage")).get("creditUsage"))
    extra = {"credits_used": used, "credits_limit": limit} if used is not None or limit is not None else None
    if percent is None:
        if extra:
            return shape.UsageSnapshot(ID, alias, ref.path, extra_usage=extra)
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse", detail="no creditUsagePercent")
    period = base.as_dict(config.get("currentPeriod"))
    name, label = PERIOD_WINDOWS.get(period.get("type"), (f"period:{period.get('type') or 'unknown'}", "current period"))
    return shape.UsageSnapshot(ID, alias, ref.path, windows=[shape.Window(name, percent, shape.parse_time(period.get("end")),
                                                                          f"credits ({label})")], extra_usage=extra)
