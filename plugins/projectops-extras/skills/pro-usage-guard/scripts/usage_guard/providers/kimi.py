"""Kimi Code usage per Kimi home (KIMI_CODE_HOME, ~/.kimi-code, ~/.kimi) or KIMI_TOKEN / KIMI_API_KEY
Ported to Python with changes from Paseo (Apache-2.0) plugins/kimi-usage-source/server/usage.ts.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .. import snapshot as shape
from . import base

ID = "kimi"
LABEL = "Kimi Code"
KIMI_CODE_BASE_URL = "https://api.kimi.com/coding/v1"
# The Kimi CLI's deployments; a login writes its token to a slot derived from the deployment
DEPLOYMENTS = ({"oauthHost": "https://auth.kimi.com", "baseUrl": KIMI_CODE_BASE_URL},
               {"oauthHost": "https://auth.kimi.ai", "baseUrl": "https://api.kimi.ai/coding/v1"})
TOKEN_ENV_NAMES = ("KIMI_TOKEN", "KIMI_API_KEY")
HOME_ENV = "KIMI_CODE_HOME"
TIME_UNIT_SUFFIX = {"MINUTE": "m", "HOUR": "h", "DAY": "d", "WEEK": "w", "SECOND": "s"}


def credential_slot(deployment: dict) -> str:
    if deployment["baseUrl"] == KIMI_CODE_BASE_URL:
        return "kimi-code"
    text = json.dumps(deployment, separators=(",", ":"))
    return f"kimi-code-env-{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}"


def _homes() -> list[tuple[Path, str | None]]:
    configured = base.env_value(HOME_ENV)
    first = (Path(configured).expanduser(), HOME_ENV) if configured else (base.home() / ".kimi-code", None)
    return [first, (base.home() / ".kimi", None)]


def discover() -> list[shape.ProfileRef]:
    env_profiles = base.env_token_profiles(ID, TOKEN_ENV_NAMES)
    if env_profiles:
        return env_profiles
    for folder, note in _homes():
        if _best_slot(folder):
            return [profile_for_path(folder, note=note)]
    return []


def profile_for_path(path, source: str = "auto", note: str | None = None) -> shape.ProfileRef:
    folder = Path(path).expanduser()
    return shape.ProfileRef(ID, str(folder), f"{ID}:{folder.name}", source=source, note=note)


def _best_slot(folder: Path) -> tuple[Path, str, dict] | None:
    """(file, base url, credentials) of the slot with the latest expiry inside one Kimi home"""
    best = None
    for deployment in DEPLOYMENTS:
        path = folder / "credentials" / f"{credential_slot(deployment)}.json"
        credentials = base.as_dict(base.read_json_file(path))
        if not credentials.get("access_token"):
            continue
        expires = credentials.get("expires_at") if isinstance(credentials.get("expires_at"), (int, float)) else float("inf")
        if best is None or expires > best[0]:
            best = (expires, path, deployment["baseUrl"], credentials)
    return best[1:] if best else None


def locate_credential(ref: shape.ProfileRef) -> shape.CredentialRef:
    if base.is_env_profile(ref, TOKEN_ENV_NAMES):
        return shape.CredentialRef("env", ref.note)
    slot = _best_slot(Path(ref.path)) if ref.path else None
    return shape.CredentialRef("file", str(slot[0])) if slot else shape.CredentialRef("none")


def fetch(ref: shape.ProfileRef, alias: str) -> shape.UsageSnapshot:
    if base.is_env_profile(ref, TOKEN_ENV_NAMES):
        token, base_url, expires = base.env_value(ref.note), KIMI_CODE_BASE_URL, None
    else:
        slot = _best_slot(Path(ref.path)) if ref.path else None
        if not slot:
            return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "sign_in", tool=LABEL, command="kimi")
        _path, base_url, credentials = slot
        token, expires = credentials["access_token"], shape.parse_time(credentials.get("expires_at"))
    if expires and expires <= datetime.now(timezone.utc):
        return shape.failed(ref, alias, shape.STATUS_STALE_TOKEN, "open_tool", detail="token expired", tool=LABEL, command="kimi")
    answer = base.http_request(f"{base_url}/usages", {"Authorization": f"Bearer {token}", "Accept": "application/json"})
    if answer.status != 200:
        return base.classify_http_failure(ref, alias, answer, LABEL, "kimi")
    return parse_usage(ref, alias, answer.json())


def parse_usage(ref: shape.ProfileRef, alias: str, data) -> shape.UsageSnapshot:
    if not isinstance(data, dict):
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse", detail="body is not a JSON object")
    windows, taken = [], set()
    usage = base.as_dict(data.get("usage"))
    if _has_usage(usage):
        windows.append(_window(_unique("coding_usage", taken), _label(usage) or "usage limit", usage))
    for index, raw in enumerate(base.as_list(data.get("limits"))):
        limit = base.as_dict(raw)
        detail = base.as_dict(limit.get("detail"))
        fields = detail if _has_usage(detail) else limit
        if not _has_usage(fields):
            continue
        window_meta = base.as_dict(limit.get("window"))
        duration = window_meta.get("duration", limit.get("duration", fields.get("duration")))
        unit = str(window_meta.get("timeUnit") or limit.get("timeUnit") or fields.get("timeUnit") or "")
        unit = unit.upper().replace("TIME_UNIT_", "")
        if isinstance(duration, (int, float)) and duration > 0 and unit in TIME_UNIT_SUFFIX:
            name = f"limit:{int(duration)}{TIME_UNIT_SUFFIX[unit]}"
        else:
            name = f"limit:{_id_part(_label(limit, fields) or str(index + 1))}"
        windows.append(_window(_unique(name, taken), _label(limit, fields) or name, fields))
    if not windows:
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse", detail="no usage or limits[]")
    return shape.UsageSnapshot(ID, alias, ref.path, windows=windows)


def _has_usage(fields: dict) -> bool:
    return any(key in fields for key in ("limit", "used", "remaining"))


def _window(name: str, label: str, fields: dict) -> shape.Window:
    limit, used, remaining = (_number(fields.get(key)) for key in ("limit", "used", "remaining"))
    percent = None
    if limit and limit > 0:
        used_value = used if used is not None else (limit - remaining if remaining is not None else None)
        percent = shape.to_percent(used_value / limit * 100) if used_value is not None else None
    reset = fields.get("resetTime") or fields.get("resetAt") or fields.get("reset_time") or fields.get("reset_at")
    return shape.Window(name, percent, shape.parse_time(reset), label)


def _number(value) -> float | None:
    try:
        return float(value) if value is not None and not isinstance(value, bool) else None
    except (TypeError, ValueError):
        return None


def _label(*sources: dict) -> str | None:
    for source in sources:
        for key in ("name", "title", "scope"):
            if isinstance(source.get(key), str) and source[key].strip():
                return source[key].strip()
    return None


def _id_part(text: str) -> str:
    return re.sub(r"^_+|_+$", "", re.sub(r"[^a-z0-9]+", "_", text.lower()))


def _unique(name: str, taken: set) -> str:
    candidate, suffix = name, 2
    while candidate in taken:
        candidate, suffix = f"{name}_{suffix}", suffix + 1
    taken.add(candidate)
    return candidate
