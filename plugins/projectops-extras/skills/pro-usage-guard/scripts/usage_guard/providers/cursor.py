"""Cursor plan usage from the desktop app login (state.vscdb) or the cursor-agent login (keychain or auth.json)
Ported to Python with changes from Paseo (Apache-2.0) plugins/cursor-usage-source/server/usage.ts.
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from .. import snapshot as shape
from . import base

ID = "cursor"
LABEL = "Cursor"
USAGE_URL = "https://api2.cursor.sh/aiserver.v1.DashboardService/GetCurrentPeriodUsage"
ACCESS_TOKEN_KEY = "cursorAuth/accessToken"
LEGACY_AUTH_KEY = "cursorAuthStatus"
# Electron safeStorage ciphertext: only Cursor can decrypt it, so it is skipped
ENCRYPTED_PREFIX = "cursor-safe-storage:"
KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT = "cursor-access-token", "cursor-user"
KEYCHAIN_LOCATOR = f"keychain:{KEYCHAIN_SERVICE}"
TOKEN_ENV_NAMES = ("CURSOR_ACCESS_TOKEN", "CURSOR_TOKEN")
PLAN_WINDOWS = (("totalPercentUsed", "plan_usage", "plan total", shape.SCOPE_ACCOUNT),
                ("autoPercentUsed", "cursor_usage", "Cursor models", shape.SCOPE_POOL),
                ("apiPercentUsed", "third_party_usage", "third-party models", shape.SCOPE_POOL))


def _candidates() -> list[str]:
    """Credential stores in Paseo's order: env, desktop state.vscdb, cursor-agent auth.json, macOS keychain"""
    home, app_data, xdg = base.home(), os.environ.get("APPDATA"), os.environ.get("XDG_CONFIG_HOME")
    state = ("Cursor", "User", "globalStorage", "state.vscdb")
    paths = [f"env:{name}" for name in TOKEN_ENV_NAMES]
    if app_data:
        paths.append(str(Path(app_data).joinpath(*state)))
    paths.append(str(home.joinpath("Library", "Application Support", *state)))
    if xdg:
        paths.append(str(Path(xdg).joinpath(*state)))
    paths.append(str(home.joinpath(".config", *state)))
    if app_data:
        paths.append(str(Path(app_data) / "Cursor" / "auth.json"))
    if xdg:
        paths.append(str(Path(xdg) / "cursor" / "auth.json"))
    paths.append(str(home / ".config" / "cursor" / "auth.json"))
    if base.is_macos():
        paths += [str(home / ".cursor" / "auth.json"), KEYCHAIN_LOCATOR]
    return list(dict.fromkeys(paths))


def discover() -> list[shape.ProfileRef]:
    """One profile per distinct login (desktop and cursor-agent may be different accounts)"""
    profiles, seen = [], set()
    for locator in _candidates():
        # Keychain: attribute check only (reading the secret here could raise an access dialog)
        if locator == KEYCHAIN_LOCATOR:
            if base.keychain_item_exists(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT):
                profiles.append(profile_for_path(locator))
            continue
        token = _read_token(locator)
        if not token or token in seen:
            continue
        seen.add(token)
        profiles.append(profile_for_path(locator))
    return profiles


def profile_for_path(path, source: str = "auto", note: str | None = None) -> shape.ProfileRef:
    text = str(path)
    if text.startswith("env:") or text == KEYCHAIN_LOCATOR:
        name = text.split(":", 1)[1] if text.startswith("env:") else "agent-keychain"
        return base.single_profile(ID, None, name, source=source, note=text)
    name = "desktop" if text.endswith("state.vscdb") else f"agent-{Path(text).parent.name}"
    return base.single_profile(ID, text, name, source=source, note=note)


def _locator(ref: shape.ProfileRef) -> str:
    return ref.note if ref.note and (ref.note.startswith("env:") or ref.note == KEYCHAIN_LOCATOR) else ref.path or ""


def _usable(value) -> str | None:
    token = str(value or "").strip()
    return token if token and not token.startswith(ENCRYPTED_PREFIX) else None


def _read_token(locator: str) -> str | None:
    if locator.startswith("env:"):
        return _usable(os.environ.get(locator[4:]))
    if locator == KEYCHAIN_LOCATOR:
        return _usable(base.keychain_secret(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT))
    if locator.endswith("state.vscdb"):
        return _token_from_state(Path(locator))
    return _usable(base.as_dict(base.read_json_file(locator)).get("accessToken"))


def _token_from_state(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=2)
    except sqlite3.Error:
        return None
    try:
        values = dict(connection.execute("SELECT key, value FROM ItemTable WHERE key IN (?, ?)",
                                          (ACCESS_TOKEN_KEY, LEGACY_AUTH_KEY)).fetchall())
    except sqlite3.Error:
        return None
    finally:
        connection.close()
    modern = values.get(ACCESS_TOKEN_KEY)
    modern = modern.decode("utf-8", errors="replace") if isinstance(modern, bytes) else modern
    if _usable(modern):
        return _usable(modern)
    try:
        return _usable(base.as_dict(json.loads(values.get(LEGACY_AUTH_KEY) or "")).get("accessToken"))
    except ValueError:
        return None


def locate_credential(ref: shape.ProfileRef) -> shape.CredentialRef:
    locator = _locator(ref)
    if locator.startswith("env:"):
        return shape.CredentialRef("env", locator[4:])
    if locator == KEYCHAIN_LOCATOR:
        return shape.CredentialRef("keychain", f"{KEYCHAIN_SERVICE}/{KEYCHAIN_ACCOUNT}")
    return shape.CredentialRef("file", locator) if locator and Path(locator).is_file() else shape.CredentialRef("none")


def fetch(ref: shape.ProfileRef, alias: str) -> shape.UsageSnapshot:
    token = _read_token(_locator(ref))
    # The desktop app refreshes its own login; cursor-agent logins are refreshed by `cursor-agent login`
    command = "Cursor" if (ref.path or "").endswith("state.vscdb") else "cursor-agent login"
    if not token:
        return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "sign_in", tool=LABEL, command=command)
    answer = base.http_request(USAGE_URL, {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                           "Connect-Protocol-Version": "1"}, method="POST", body=b"{}")
    if answer.status != 200:
        return base.classify_http_failure(ref, alias, answer, LABEL, command)
    return parse_usage(ref, alias, answer.json())


def parse_usage(ref: shape.ProfileRef, alias: str, data) -> shape.UsageSnapshot:
    if not isinstance(data, dict):
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse", detail="body is not a JSON object")
    plan_usage = base.as_dict(data.get("planUsage"))
    cycle_end = shape.parse_time(data.get("billingCycleEnd"))
    windows = [shape.Window(name, shape.to_percent(plan_usage.get(key)), cycle_end, label, scope)
               for key, name, label, scope in PLAN_WINDOWS if shape.to_percent(plan_usage.get(key)) is not None]
    extra = None
    if plan_usage and not windows:
        to_dollars = lambda cents: round(cents / 100, 2) if isinstance(cents, (int, float)) else None  # noqa: E731
        extra = {"spend_usd": to_dollars(plan_usage.get("totalSpend")), "limit_usd": to_dollars(plan_usage.get("limit")),
                 "remaining_usd": to_dollars(plan_usage.get("remaining"))}
    if not windows and not extra:
        return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse", detail="no planUsage")
    return shape.UsageSnapshot(ID, alias, ref.path, windows=windows, extra_usage=extra)
