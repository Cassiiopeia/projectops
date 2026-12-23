"""Claude Code usage per config folder (~/.claude, ~/.claude-*, CLAUDE_CONFIG_DIR, extra paths)
Ported to Python with changes from Paseo (Apache-2.0) plugins/claude-usage-source/server/usage.ts (credentials, keychain naming, parsing, plan)
and Orca (MIT) src/main/rate-limits/providers/claude/claude-usage-error-classification.ts (error classification).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from .. import snapshot as shape
from . import base

ID = "claude"
LABEL = "Claude Code"
USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
PROFILE_URL = "https://api.anthropic.com/api/oauth/profile"
OAUTH_BETA = "oauth-2025-04-20"
USER_AGENT = "claude-code/2.1.0"
KEYCHAIN_SERVICE = "Claude Code-credentials"
# Claude Code's keychain account: $USER when it is a plain name, else this fallback
KEYCHAIN_FALLBACK_ACCOUNT = "claude-code-user"
KEYCHAIN_ACCOUNT_PATTERN = re.compile(r"^[a-zA-Z0-9._-]+$")
CREDENTIALS_FILE = ".credentials.json"
CONFIG_DIR_ENV = "CLAUDE_CONFIG_DIR"
DEFAULT_FOLDER = ".claude"
EXTRA_FOLDER_GLOB = ".claude-*"
# A folder counts as a profile once Claude Code has written one of these
PROFILE_MARKERS = ("settings.json", ".claude.json", "projects", CREDENTIALS_FILE)
SCOPED_WEEKLY_KIND = "weekly_scoped"
# Legacy top-level model windows, before limits[] existed
LEGACY_MODEL_WINDOWS = (("seven_day_opus", "opus"), ("seven_day_omelette", "omelette"))
# rate_limit_tier suffix such as default_claude_max_20x > "20x"
TIER_MULTIPLIER = re.compile(r"^\d+x$", re.IGNORECASE)


# Discovery

def discover() -> list[shape.ProfileRef]:
    found: dict[str, shape.ProfileRef] = {}
    default_folder = base.home() / DEFAULT_FOLDER
    if _is_profile_folder(default_folder):
        found[str(default_folder)] = profile_for_path(default_folder)
    for folder in sorted(base.home().glob(EXTRA_FOLDER_GLOB)):
        if folder.is_dir() and _is_profile_folder(folder):
            found.setdefault(str(folder), profile_for_path(folder))
    configured = base.env_value(CONFIG_DIR_ENV)
    if configured:
        folder = Path(configured).expanduser()
        if folder.is_dir():
            found.setdefault(str(folder), profile_for_path(folder, note=CONFIG_DIR_ENV))
    return list(found.values())


def profile_for_path(path: str | Path, source: str = "auto", note: str | None = None) -> shape.ProfileRef:
    folder = Path(path).expanduser()
    return shape.ProfileRef(ID, str(folder), f"{ID}:{folder.name}", source=source, note=note)


def _is_profile_folder(folder: Path) -> bool:
    return folder.is_dir() and any((folder / marker).exists() for marker in PROFILE_MARKERS)


# Credential location

def keychain_service_for(path: str) -> str:
    """~/.claude > plain service; any other folder > service + "-" + first 8 hex of sha256(NFC folder path)"""
    folder = Path(path).expanduser()
    if folder == base.home() / DEFAULT_FOLDER:
        return KEYCHAIN_SERVICE
    digest = hashlib.sha256(unicodedata.normalize("NFC", str(folder)).encode("utf-8")).hexdigest()
    return f"{KEYCHAIN_SERVICE}-{digest[:8]}"


def keychain_account() -> str:
    user = os.environ.get("USER") or ""
    return user if KEYCHAIN_ACCOUNT_PATTERN.match(user) else KEYCHAIN_FALLBACK_ACCOUNT


def locate_credential(ref: shape.ProfileRef) -> shape.CredentialRef:
    service = keychain_service_for(ref.path)
    if base.is_macos() and base.keychain_item_exists(service) is not False:
        return shape.CredentialRef("keychain", service)
    credentials_file = Path(ref.path) / CREDENTIALS_FILE
    if credentials_file.is_file():
        return shape.CredentialRef("file", str(credentials_file))
    return shape.CredentialRef("none")


def _read_oauth(ref: shape.ProfileRef) -> dict | None:
    """claudeAiOauth block with an accessToken: keychain (account-specific, then any account), then the file"""
    candidates = []
    if base.is_macos():
        service = keychain_service_for(ref.path)
        candidates += [lambda: base.keychain_secret(service, keychain_account()), lambda: base.keychain_secret(service)]
    candidates.append(lambda: _file_text(Path(ref.path) / CREDENTIALS_FILE))
    for read in candidates:
        raw = read()
        if not raw:
            continue
        try:
            oauth = base.as_dict(base.as_dict(json.loads(raw)).get("claudeAiOauth"))
        except ValueError:
            continue
        if isinstance(oauth.get("accessToken"), str) and oauth["accessToken"]:
            return oauth
    return None


def _file_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


# Plan

def plan_label(subscription_type: str | None, rate_limit_tier: str | None) -> str | None:
    """("max", "default_claude_max_20x") > "Max 20x"; ("pro", None) > "Pro"; no subscription > None"""
    if not subscription_type or not str(subscription_type).strip():
        return None
    text = str(subscription_type).strip()
    label = text[0].upper() + text[1:]
    tier = str(rate_limit_tier or "").split("_")[-1]
    return f"{label} {tier}" if TIER_MULTIPLIER.match(tier) else label


def _plan_from_profile(token: str) -> str | None:
    """Organization plan from /api/oauth/profile (organization_type claude_<plan>); email is never kept"""
    answer = base.http_request(PROFILE_URL, _headers(token))
    data = answer.json() if answer.status == 200 else None
    organization = base.as_dict(base.as_dict(data).get("organization"))
    kind = str(organization.get("organization_type") or "").strip()
    return plan_label(kind[len("claude_"):], organization.get("rate_limit_tier")) if kind.startswith("claude_") else None


# Fetch

def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json", "anthropic-beta": OAUTH_BETA,
            "User-Agent": USER_AGENT}


def fetch(ref: shape.ProfileRef, alias: str) -> shape.UsageSnapshot:
    oauth = _read_oauth(ref)
    if not oauth:
        return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "sign_in", tool=LABEL, command=_open_command(ref))
    expires_at = shape.parse_time(oauth.get("expiresAt"))
    if expires_at and expires_at <= datetime.now(timezone.utc):
        # The access token lasts hours; with a refresh token the next start of Claude Code signs in by itself
        if _can_renew(oauth):
            return shape.failed(ref, alias, shape.STATUS_RENEWS_ON_START, "renews_on_start", tool=LABEL,
                                command=_open_command(ref))
        return shape.failed(ref, alias, shape.STATUS_STALE_TOKEN, "sign_in_again", detail="sign-in expired",
                            tool=LABEL, command=_open_command(ref))
    token = oauth["accessToken"]
    answer = base.http_request(USAGE_URL, _headers(token))
    if answer.status != 200:
        return classify_failure(ref, alias, answer)
    plan = plan_label(oauth.get("subscriptionType"), oauth.get("rateLimitTier")) or _plan_from_profile(token)
    return parse_usage(ref, alias, answer.json(), plan)


def _can_renew(oauth: dict) -> bool:
    """A refresh token that has not run out. Never used here: two programs renewing one sign-in can sign the user out"""
    ends_at = shape.parse_time(oauth.get("refreshTokenExpiresAt"))
    return bool(oauth.get("refreshToken")) and (ends_at is None or ends_at > datetime.now(timezone.utc))


def classify_failure(ref: shape.ProfileRef, alias: str, answer: base.HttpAnswer) -> shape.UsageSnapshot:
    """401 stale, 403 user:profile missing scope else stale, 429 rate limited, 5xx server, no answer network"""
    command = _open_command(ref)
    if answer.status == 0:
        return shape.failed(ref, alias, shape.STATUS_NETWORK, "retry_later", detail=answer.error)
    if answer.status == 429:
        return shape.failed(ref, alias, shape.STATUS_RATE_LIMITED, "rate_limited", detail="HTTP 429",
                            retry_at=base.retry_at_from(answer.retry_after))
    message = base.error_message_of(answer)
    if answer.status == 401:
        return shape.failed(ref, alias, shape.STATUS_STALE_TOKEN, "sign_in_again", detail=message, tool=LABEL, command=command)
    if answer.status == 403:
        if "user:profile" in message:
            return shape.failed(ref, alias, shape.STATUS_MISSING_SCOPE, "sign_in_again", detail=message,
                                tool=LABEL, command=command)
        return shape.failed(ref, alias, shape.STATUS_STALE_TOKEN, "open_tool", detail=message, tool=LABEL, command=command)
    return shape.failed(ref, alias, shape.STATUS_SERVER, "retry_later", detail=message)


def parse_usage(ref: shape.ProfileRef, alias: str, data, plan: str | None) -> shape.UsageSnapshot:
    if not isinstance(data, dict):
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse", detail="body is not a JSON object",
                            plan=plan)
    windows = []
    for field, label in (("five_hour", "5h"), ("seven_day", "weekly")):
        window = _window_from(field, label, base.as_dict(data.get(field)), "utilization")
        if window:
            windows.append(window)
    if _is_five_hour_not_started(data, windows):
        windows.insert(0, shape.Window(shape.WINDOW_FIVE_HOUR, 0.0, None, "5h"))
    windows += _scoped_windows(data)
    extra = _extra_usage(base.as_dict(data.get("extra_usage")))
    if not windows and not extra:
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse",
                            detail="no five_hour, seven_day or limits[] in the answer", plan=plan)
    return shape.UsageSnapshot(ID, alias, ref.path, plan=plan, windows=windows, extra_usage=extra)


def _is_five_hour_not_started(data: dict, windows: list[shape.Window]) -> bool:
    """The weekly window was read but five_hour carries no value: nothing is spent in a 5-hour window yet"""
    raw = data.get("five_hour")
    has_no_value = raw is None or (isinstance(raw, dict) and raw.get("utilization") is None)
    return has_no_value and any(window.name == shape.WINDOW_SEVEN_DAY for window in windows)


def _window_from(name: str, label: str, raw: dict, percent_key: str, scope: str = shape.SCOPE_ACCOUNT) -> shape.Window | None:
    percent = shape.to_percent(raw.get(percent_key))
    if percent is None:
        return None
    return shape.Window(name, percent, shape.parse_time(raw.get("resets_at")), label, scope)


def _scoped_windows(data: dict) -> list[shape.Window]:
    """limits[] weekly_scoped entries win over the legacy seven_day_<model> keys for the same name"""
    by_name: dict[str, shape.Window] = {}
    for field, model in LEGACY_MODEL_WINDOWS:
        window = _window_from(f"{shape.WINDOW_WEEKLY_PREFIX}{model}", f"weekly {model}", base.as_dict(data.get(field)),
                              "utilization", shape.SCOPE_MODEL)
        if window:
            by_name[window.name] = window
    for entry in base.as_list(data.get("limits")):
        entry = base.as_dict(entry)
        if entry.get("kind") != SCOPED_WEEKLY_KIND:
            continue
        name = _scope_name(base.as_dict(entry.get("scope")))
        if not name:
            continue
        twin = by_name.get(name)
        percent = shape.to_percent(entry.get("percent"))
        resets_at = shape.parse_time(entry.get("resets_at"))
        by_name[name] = shape.Window(name, percent if percent is not None else twin.used_percent if twin else None,
                                     resets_at or (twin.resets_at if twin else None),
                                     name.replace(shape.WINDOW_WEEKLY_PREFIX, "weekly ", 1), shape.SCOPE_MODEL)
    return [window for window in by_name.values() if window.used_percent is not None]


def _scope_name(scope: dict) -> str | None:
    """scope.model > weekly:<display name, lower case>; scope.surface > weekly:surface:<name>"""
    for dimension, prefix in (("model", shape.WINDOW_WEEKLY_PREFIX), ("surface", f"{shape.WINDOW_WEEKLY_PREFIX}surface:")):
        entry = base.as_dict(scope.get(dimension))
        name = str(entry.get("display_name") or entry.get("id") or "").strip()
        if name:
            return prefix + name.lower()
    return None


def _extra_usage(raw: dict) -> dict | None:
    """Paid overage: enabled flag, used and monthly limit (USD cents > dollars when the currency is USD)"""
    if not raw:
        return None
    used, limit = raw.get("used_credits"), raw.get("monthly_limit")
    is_usd = str(raw.get("currency") or "").upper() == "USD"
    to_amount = (lambda cents: round(cents / 100, 2)) if is_usd else (lambda value: value)
    return {"is_enabled": raw.get("is_enabled"), "currency": raw.get("currency"),
            "used": to_amount(used) if isinstance(used, (int, float)) else None,
            "monthly_limit": to_amount(limit) if isinstance(limit, (int, float)) else None}


def _open_command(ref: shape.ProfileRef) -> str:
    folder = Path(ref.path).expanduser()
    return "claude" if folder == base.home() / DEFAULT_FOLDER else f"CLAUDE_CONFIG_DIR={folder} claude"
