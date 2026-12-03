"""MiniMax token-plan usage (~/.mmx/credentials.json, ~/.mmx/config.json or MINIMAX_API_KEY)
Ported to Python with changes from Paseo (Apache-2.0) plugins/minimax-usage-source/server/usage.ts.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .. import snapshot as shape
from . import base

ID = "minimax"
LABEL = "MiniMax"
GLOBAL_BASE_URL = "https://api.minimax.io"
CN_BASE_URL = "https://api.minimaxi.com"
TOKEN_ENV = "MINIMAX_API_KEY"


def _stores() -> list[Path]:
    folder = base.home() / ".mmx"
    return [folder / "credentials.json", folder / "config.json"]


def discover() -> list[shape.ProfileRef]:
    env_profiles = base.env_token_profiles(ID, (TOKEN_ENV,))
    if env_profiles:
        return env_profiles
    for store in _stores():
        if read_auth(store):
            return [base.single_profile(ID, store, store.parent.name)]
    return []


def profile_for_path(path, source: str = "auto", note: str | None = None) -> shape.ProfileRef:
    return base.single_profile(ID, path, Path(path).expanduser().parent.name, source=source, note=note)


def _base_url(explicit, region=None) -> str:
    if isinstance(explicit, str) and explicit.startswith("http"):
        return explicit.rstrip("/")
    return CN_BASE_URL if region == "cn" else GLOBAL_BASE_URL


def read_auth(path) -> tuple[str, str, str | None] | None:
    """(token, base url, expires_at) from credentials.json (OAuth) or config.json (api_key, then oauth)"""
    raw = base.as_dict(base.read_json_file(path))
    if Path(path).name == "credentials.json":
        token = raw.get("access_token")
        return (token, _base_url(raw.get("resource_url")), raw.get("expires_at")) if token else None
    if raw.get("api_key"):
        return raw["api_key"], _base_url(raw.get("base_url"), raw.get("region")), None
    oauth = base.as_dict(raw.get("oauth"))
    if oauth.get("access_token"):
        return (oauth["access_token"], _base_url(oauth.get("resource_url") or raw.get("base_url"), raw.get("region")),
                oauth.get("expires_at"))
    return None


def locate_credential(ref: shape.ProfileRef) -> shape.CredentialRef:
    if base.is_env_profile(ref, (TOKEN_ENV,)):
        return shape.CredentialRef("env", TOKEN_ENV)
    return shape.CredentialRef("file", ref.path) if ref.path and read_auth(ref.path) else shape.CredentialRef("none")


def fetch(ref: shape.ProfileRef, alias: str) -> shape.UsageSnapshot:
    if base.is_env_profile(ref, (TOKEN_ENV,)):
        auth = (base.env_value(TOKEN_ENV), _base_url(base.env_value("MINIMAX_BASE_URL")), None)
    else:
        auth = read_auth(ref.path) if ref.path else None
    if not auth or not auth[0]:
        return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "sign_in", tool=LABEL, command="mmx")
    token, base_url, expires_at = auth
    expires = shape.parse_time(expires_at)
    if expires and expires <= datetime.now(timezone.utc):
        return shape.failed(ref, alias, shape.STATUS_STALE_TOKEN, "open_tool", detail="token expired", tool=LABEL, command="mmx")
    answer = base.http_request(f"{base_url}/v1/token_plan/remains",
                               {"Authorization": f"Bearer {token}", "Accept": "application/json"})
    if answer.status != 200:
        return base.classify_http_failure(ref, alias, answer, LABEL, "mmx")
    return parse_usage(ref, alias, answer.json())


def parse_usage(ref: shape.ProfileRef, alias: str, data) -> shape.UsageSnapshot:
    """Failures arrive inside a 200: base_resp.status_code != 0 (2062 = no token plan)"""
    if not isinstance(data, dict):
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse", detail="body is not a JSON object")
    status = base.as_dict(data.get("base_resp"))
    if isinstance(status.get("status_code"), (int, float)) and status["status_code"] != 0:
        return shape.failed(ref, alias, shape.STATUS_UNSUPPORTED, "no_quota",
                            detail=str(status.get("status_msg") or status["status_code"])[:200])
    windows = []
    for model in base.as_list(data.get("model_remains")):
        model = base.as_dict(model)
        name = str(model.get("model_name") or "token-plan")
        for kind, prefix, end_key in (("interval", "interval", "end_time"), ("weekly", "weekly", "weekly_end_time")):
            used = _used_percent(model, kind)
            if used is not None:
                windows.append(shape.Window(f"{prefix}:{name.lower()}", used, shape.parse_time(model.get(end_key)),
                                            f"{name} {kind}", shape.SCOPE_MODEL))
    if not windows:
        return shape.failed(ref, alias, shape.STATUS_UNSUPPORTED, "no_quota", detail="no active coding plan")
    return shape.UsageSnapshot(ID, alias, ref.path, windows=windows)


def _used_percent(model: dict, kind: str) -> float | None:
    """100 - remaining_percent, else (total - remaining count) / total"""
    remaining_percent = model.get(f"current_{kind}_remaining_percent")
    if isinstance(remaining_percent, (int, float)):
        return shape.to_percent(100 - remaining_percent)
    total, used = model.get(f"current_{kind}_total_count"), model.get(f"current_{kind}_usage_count")
    if isinstance(total, (int, float)) and isinstance(used, (int, float)) and total > 0:
        return shape.to_percent(used / total * 100)
    return None
