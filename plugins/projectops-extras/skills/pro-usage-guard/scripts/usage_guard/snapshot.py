"""Profile, credential and usage snapshot shapes shared by every provider and command
Tokens never live in these objects: a CredentialRef names where a token is, never its value.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

# Snapshot status: ok, or why usage could not be read
STATUS_OK = "ok"
STATUS_STALE_TOKEN = "stale_token"        # expired or rejected login (401, most 403)
STATUS_RENEWS_ON_START = "renews_on_start"  # signed in; only the short access token ran out, the tool renews it itself
STATUS_MISSING_SCOPE = "missing_scope"    # login lacks the scope the usage endpoint needs
STATUS_RATE_LIMITED = "rate_limited"      # 429 from the usage endpoint
STATUS_SERVER = "server"                  # 5xx or another unexpected HTTP answer
STATUS_NO_CREDENTIAL = "no_credential"    # no stored login, or the tool itself is missing
STATUS_UNSUPPORTED = "unsupported"        # no usage source for this provider or plan
STATUS_PARSE_ERROR = "parse_error"        # answer had none of the fields we need
STATUS_NETWORK = "network"                # request did not complete
FAILURE_STATUSES = (STATUS_STALE_TOKEN, STATUS_MISSING_SCOPE, STATUS_RATE_LIMITED, STATUS_SERVER,
                    STATUS_NO_CREDENTIAL, STATUS_UNSUPPORTED, STATUS_PARSE_ERROR, STATUS_NETWORK,
                    STATUS_RENEWS_ON_START)

# Common window names; provider-specific limits keep their own prefixed names
WINDOW_FIVE_HOUR = "five_hour"
WINDOW_SEVEN_DAY = "seven_day"
WINDOW_WEEKLY_PREFIX = "weekly:"
# strftime form of every UTC moment that is saved or answered
UTC_TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
# Window scope: only account windows are the profile's real limit; model / pool windows stop it only for that model
SCOPE_ACCOUNT, SCOPE_MODEL, SCOPE_POOL = "account", "model", "pool"


@dataclass(frozen=True)
class ProfileRef:
    """One account of one provider on this machine (path = config folder or credential file, None if keychain-only)"""
    provider: str
    path: str | None
    default_alias: str
    source: str = "auto"          # auto (discovered), extra_path, saved
    note: str | None = None       # e.g. "CLAUDE_CONFIG_DIR"


@dataclass(frozen=True)
class CredentialRef:
    """Where a token lives. kind: keychain, file, env, cli, none"""
    kind: str
    location: str | None = None


@dataclass
class Window:
    name: str
    used_percent: float | None
    resets_at: datetime | None    # UTC
    label: str
    scope: str = "account"        # account: the whole profile's limit; model / pool: one model or model group
    estimate: dict | None = None  # set when used_percent is estimated: last_used_percent, rate_per_hour, is_after_reset

    @property
    def is_account_wide(self) -> bool:
        return self.scope == SCOPE_ACCOUNT

    def to_dict(self) -> dict:
        view = {"name": self.name, "used_percent": self.used_percent, "label": self.label, "scope": self.scope,
                "resets_at": to_utc_iso(self.resets_at)}
        if self.estimate:
            view["estimated"] = True
            view["estimate"] = self.estimate
        return view


@dataclass
class UsageSnapshot:
    provider: str
    profile_alias: str
    profile_path: str | None
    status: str = STATUS_OK
    plan: str | None = None
    windows: list[Window] = field(default_factory=list)
    extra_usage: dict | None = None
    error_hint: str | None = None       # filled from hint_code in the user's language
    hint_code: str | None = None        # i18n key under "hints", e.g. open_tool
    hint_params: dict = field(default_factory=dict)
    failure_detail: str | None = None   # source's own failure wording (HTTP status, CLI message), never a token
    retry_at: datetime | None = None    # rate_limited: Retry-After
    is_stale: bool = False              # windows come from the last good reading (the live read failed)
    stale_error: str | None = None      # status of the failed live read behind a stale answer
    is_shared: bool = False             # another session read it within the share window; no call made
    fetched_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))  # when the windows were read

    def window(self, name: str) -> Window | None:
        return next((item for item in self.windows if item.name == name), None)

    def to_dict(self) -> dict:
        return {"provider": self.provider, "profile_alias": self.profile_alias, "profile_path": self.profile_path,
                "status": self.status, "plan": self.plan, "windows": [item.to_dict() for item in self.windows],
                "extra_usage": self.extra_usage, "error_hint": self.error_hint,
                "failure_detail": self.failure_detail, "retry_after": to_utc_iso(self.retry_at),
                "stale": self.is_stale, "estimated": self.is_stale, "stale_error": self.stale_error,
                "shared": self.is_shared,
                "fetched_at": to_utc_iso(self.fetched_at)}


def failed(ref: ProfileRef, alias: str, status: str, hint: str | None = None, detail: str | None = None,
           retry_at: datetime | None = None, plan: str | None = None, **hint_params) -> UsageSnapshot:
    """Failure snapshot; hint is an i18n key under "hints" and hint_params fill its placeholders"""
    return UsageSnapshot(ref.provider, alias, ref.path, status=status, hint_code=hint, hint_params=hint_params,
                         failure_detail=detail, retry_at=retry_at, plan=plan)


def to_utc_iso(moment: datetime | None) -> str | None:
    return moment.astimezone(timezone.utc).strftime(UTC_TIMESTAMP_FORMAT) if moment else None


def parse_time(value) -> datetime | None:
    """ISO text, epoch seconds or epoch milliseconds > aware UTC datetime (None when unreadable or epoch 0)"""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = value / 1000 if abs(value) >= 10_000_000_000 else value
        return datetime.fromtimestamp(seconds, timezone.utc) if seconds > 0 else None
    text = str(value).strip()
    try:
        return parse_time(float(text))
    except ValueError:
        pass
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    moment = moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc) if moment.timestamp() > 0 else None


def to_percent(value) -> float | None:
    """Number or numeric text > 0..100 float (None when not reported)"""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return max(0.0, min(100.0, round(number, 1)))
