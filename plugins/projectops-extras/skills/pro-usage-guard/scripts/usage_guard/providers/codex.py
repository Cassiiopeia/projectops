"""Codex usage per Codex home (~/.codex, CODEX_HOME, extra paths) through the ChatGPT backend
Ported to Python with changes from Paseo (Apache-2.0) plugins/codex-usage-source/server/usage.ts (auth.json, request, window mapping).
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .. import snapshot as shape
from . import base

ID = "codex"
LABEL = "Codex"
USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"
AUTH_FILE = "auth.json"
HOME_ENV = "CODEX_HOME"
DEFAULT_FOLDER = ".codex"
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"
OPENAI_AUTH_CLAIM = "https://api.openai.com/auth"
# limit_window_seconds > common window name
WINDOW_BY_SECONDS = {18000: shape.WINDOW_FIVE_HOUR, 604800: shape.WINDOW_SEVEN_DAY}


def discover() -> list[shape.ProfileRef]:
    folders = []
    configured = base.env_value(HOME_ENV)
    if configured:
        folders.append((Path(configured).expanduser(), HOME_ENV))
    folders.append((base.home() / DEFAULT_FOLDER, None))
    found: dict[str, shape.ProfileRef] = {}
    for folder, note in folders:
        if (folder / AUTH_FILE).is_file():
            found.setdefault(str(folder), profile_for_path(folder, note=note))
    return list(found.values())


def profile_for_path(path: str | Path, source: str = "auto", note: str | None = None) -> shape.ProfileRef:
    folder = Path(path).expanduser()
    return shape.ProfileRef(ID, str(folder), f"{ID}:{folder.name}", source=source, note=note)


def locate_credential(ref: shape.ProfileRef) -> shape.CredentialRef:
    auth_file = Path(ref.path) / AUTH_FILE
    return shape.CredentialRef("file", str(auth_file)) if auth_file.is_file() else shape.CredentialRef("none")


def fetch(ref: shape.ProfileRef, alias: str) -> shape.UsageSnapshot:
    tokens = base.as_dict(base.as_dict(base.read_json_file(Path(ref.path) / AUTH_FILE)).get("tokens"))
    token = tokens.get("access_token")
    if not isinstance(token, str) or not token:
        # An API-key login has no subscription usage to read
        return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "sign_in", tool=LABEL, command=_open_command(ref))
    claims = base.jwt_claims(token)
    expires_at = shape.parse_time(claims.get("exp"))
    if expires_at and expires_at <= datetime.now(timezone.utc):
        return shape.failed(ref, alias, shape.STATUS_STALE_TOKEN, "open_tool", detail="token expired",
                            tool=LABEL, command=_open_command(ref))
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": USER_AGENT}
    if isinstance(tokens.get("account_id"), str) and tokens["account_id"]:
        headers["ChatGPT-Account-Id"] = tokens["account_id"]
    answer = base.http_request(USAGE_URL, headers)
    claim_plan = base.as_dict(claims.get(OPENAI_AUTH_CLAIM)).get("chatgpt_plan_type")
    if answer.status != 200:
        return classify_failure(ref, alias, answer)
    return parse_usage(ref, alias, answer.json(), claim_plan)


def classify_failure(ref: shape.ProfileRef, alias: str, answer: base.HttpAnswer) -> shape.UsageSnapshot:
    if answer.status == 0:
        return shape.failed(ref, alias, shape.STATUS_NETWORK, "retry_later", detail=answer.error)
    if answer.status in (401, 403):
        return shape.failed(ref, alias, shape.STATUS_STALE_TOKEN, "open_tool", detail=f"HTTP {answer.status}",
                            tool=LABEL, command=_open_command(ref))
    if answer.status == 429:
        return shape.failed(ref, alias, shape.STATUS_RATE_LIMITED, "rate_limited", detail="HTTP 429",
                            retry_at=base.retry_at_from(answer.retry_after))
    return shape.failed(ref, alias, shape.STATUS_SERVER, "retry_later", detail=f"HTTP {answer.status}")


def parse_usage(ref: shape.ProfileRef, alias: str, data, claim_plan: str | None = None) -> shape.UsageSnapshot:
    if not isinstance(data, dict):
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse", detail="body is not JSON (HTML?)")
    plan = _plan_label(data.get("plan_type") or claim_plan)
    windows = _rate_limit_windows(base.as_dict(data.get("rate_limit")), prefix="")
    for extra in base.as_list(data.get("additional_rate_limits")):
        extra = base.as_dict(extra)
        identity = extra.get("metered_feature") or extra.get("limit_name")
        if identity:
            windows += _rate_limit_windows(base.as_dict(extra.get("rate_limit")), prefix=f"limit:{identity}:")
    windows += _rate_limit_windows(base.as_dict(data.get("code_review_rate_limit")), prefix="code_review:")
    individual = base.as_dict(base.as_dict(data.get("spend_control")).get("individual_limit"))
    used = shape.to_percent(individual.get("used_percent"))
    if used is None and shape.to_percent(individual.get("remaining_percent")) is not None:
        used = shape.to_percent(100 - float(individual["remaining_percent"]))
    if used is not None:
        windows.append(shape.Window("individual_limit", used, shape.parse_time(individual.get("reset_at")),
                                    "spend limit"))
    credits = base.as_dict(data.get("credits")).get("balance")
    extra_usage = {"credits_balance": credits} if isinstance(credits, (int, float)) else None
    if not windows:
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse", detail="no rate_limit windows",
                            plan=plan)
    return shape.UsageSnapshot(ID, alias, ref.path, plan=plan, windows=windows, extra_usage=extra_usage)


def _rate_limit_windows(rate_limit: dict, prefix: str) -> list[shape.Window]:
    """primary/secondary slots named by their reported length; no length > primary/secondary, never assumed"""
    windows = []
    for slot, fallback in (("primary_window", "primary"), ("secondary_window", "secondary")):
        raw = base.as_dict(rate_limit.get(slot))
        used = shape.to_percent(raw.get("used_percent"))
        if used is None:
            continue
        seconds = raw.get("limit_window_seconds")
        seconds = int(seconds) if isinstance(seconds, (int, float)) and seconds > 0 else None
        name = WINDOW_BY_SECONDS.get(seconds) or (f"{seconds}s" if seconds else fallback)
        # Feature-scoped limits (limit:..., code_review:...) cap one model or feature, not the profile
        windows.append(shape.Window(prefix + name, used, shape.parse_time(raw.get("reset_at")),
                                    (prefix + name).replace("five_hour", "5h").replace("seven_day", "weekly"),
                                    shape.SCOPE_MODEL if prefix else shape.SCOPE_ACCOUNT))
    return windows


def _plan_label(plan_type) -> str | None:
    text = str(plan_type or "").strip()
    return text[0].upper() + text[1:] if text else None


def _open_command(ref: shape.ProfileRef) -> str:
    folder = Path(ref.path).expanduser()
    return "codex" if folder == base.home() / DEFAULT_FOLDER else f"CODEX_HOME={folder} codex"
