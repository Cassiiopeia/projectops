"""Antigravity usage through `agy -p /usage --output-format json` (each run refreshes the quota: on demand only)
Ported to Python with changes from Orca (MIT) src/main/rate-limits/providers/antigravity/* and src/main/antigravity/agy-credential-presence.ts
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from .. import snapshot as shape
from . import base

ID = "antigravity"
LABEL = "Antigravity"
COMMAND = "agy"
HOME_ENV = "ANTIGRAVITY_HOME"
DEFAULT_HOME_PARTS = (".gemini", "antigravity-cli")
TOKEN_FILE = "antigravity-oauth-token"
KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT = "gemini", "antigravity"
# Never add --disable-slash-commands: agy then sends /usage as a billed prompt
USAGE_ARGUMENTS = ["-p", "/usage", "--output-format", "json", "--print-timeout", "20s"]
USAGE_TIMEOUT_SECONDS = 30
VERSION_TIMEOUT_SECONDS = 5
# Before 1.1.11, /usage in print mode spends a model turn
MIN_USAGE_VERSION = (1, 1, 11)
# Keeps agy's updater from running during a probe ("true", not "1")
PROBE_ENV = {"AGY_CLI_DISABLE_AUTO_UPDATE": "true"}
# Remote shells keep the agy login in the token file, not the keyring
FILE_STORE_ENV = ("SSH_TTY", "SSH_CLIENT", "SSH_CONNECTION", "WSL_DISTRO_NAME", "WSL_INTEROP")
EXTRA_BIN_FOLDERS = ("/opt/homebrew/bin", "/usr/local/bin", "~/.local/bin")
VERSION_PATTERN = re.compile(r"(?<![\w.-])v?(\d+)\.(\d+)\.(\d+)")
WINDOW_MINUTES = {"5h": shape.WINDOW_FIVE_HOUR, "weekly": shape.WINDOW_SEVEN_DAY}
SIGNED_OUT_PHRASES = ("not logged into antigravity", "not logged in", "not signed in", "not authenticated",
                      "unauthenticated", "run agy login", "please sign in", "please log in",
                      "sign in to antigravity", "no credentials", "authentication required")
INTERACTIVE_SIGN_IN = "Authentication required. Please visit the URL"
# agy prints the account check with a one-time sign-in link: the wording is matched, the output is never kept
NOT_ELIGIBLE_PHRASE = "not eligible for antigravity"
AGY_ERROR_PREFIX = "AGY_ERROR:"


def _default_home() -> Path:
    return base.home().joinpath(*DEFAULT_HOME_PARTS)


def discover() -> list[shape.ProfileRef]:
    configured = base.env_value(HOME_ENV)
    folder = Path(configured).expanduser() if configured else _default_home()
    if not (folder.is_dir() or _find_command()):
        return []
    return [profile_for_path(folder, note=HOME_ENV if configured else None)]


def profile_for_path(path: str | Path, source: str = "auto", note: str | None = None) -> shape.ProfileRef:
    folder = Path(path).expanduser()
    return shape.ProfileRef(ID, str(folder), f"{ID}:{folder.name}", source=source, note=note)


def _find_command() -> str | None:
    found = shutil.which(COMMAND)
    if found:
        return found
    for folder in EXTRA_BIN_FOLDERS:
        candidate = Path(folder).expanduser() / COMMAND
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _uses_file_store() -> bool:
    return any(os.environ.get(name) for name in FILE_STORE_ENV) or not base.is_macos()


def locate_credential(ref: shape.ProfileRef) -> shape.CredentialRef:
    token_file = Path(ref.path) / TOKEN_FILE
    if not _uses_file_store() and base.keychain_item_exists(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT):
        return shape.CredentialRef("keychain", f"{KEYCHAIN_SERVICE}/{KEYCHAIN_ACCOUNT}")
    return shape.CredentialRef("file", str(token_file)) if token_file.is_file() else shape.CredentialRef("none")


def fetch(ref: shape.ProfileRef, alias: str) -> shape.UsageSnapshot:
    command = _find_command()
    if not command:
        return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "install_tool", tool=LABEL, command=COMMAND)
    # Credential gate first: a signed-out agy would open a browser sign-in
    if locate_credential(ref).kind == "none":
        return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "sign_in", tool=LABEL, command=COMMAND)
    environment = {**os.environ, **PROBE_ENV}
    if Path(ref.path) != _default_home():
        environment[HOME_ENV] = ref.path
    version = _read_version(command, environment)
    if version is None or version < MIN_USAGE_VERSION:
        found = ".".join(map(str, version)) if version else "unknown"
        return shape.failed(ref, alias, shape.STATUS_UNSUPPORTED, "update_tool", detail=f"agy {found}",
                            tool=LABEL, command=COMMAND)
    code, stdout, stderr = base.run_command([command, *USAGE_ARGUMENTS], USAGE_TIMEOUT_SECONDS, env=environment,
                                            cwd=str(base.home()))
    return interpret_output(ref, alias, code, stdout, stderr)


def _read_version(command: str, environment: dict) -> tuple | None:
    code, stdout, stderr = base.run_command([command, "--version"], VERSION_TIMEOUT_SECONDS, env=environment)
    match = VERSION_PATTERN.search(stdout if stdout.strip() else stderr) if code == 0 else None
    return tuple(int(part) for part in match.groups()) if match else None


def interpret_output(ref: shape.ProfileRef, alias: str, code: int | None, stdout: str, stderr: str) -> shape.UsageSnapshot:
    """Reading > interactive sign-in > billed model turn > timeout > classified error > unreadable"""
    reading = _find_envelope(stdout, _usage_buckets)
    if reading is None and code != 0 and INTERACTIVE_SIGN_IN in stderr:
        return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "sign_in", tool=LABEL, command=COMMAND)
    if reading is None and _find_envelope(stdout, _ran_model_turn):
        return shape.failed(ref, alias, shape.STATUS_UNSUPPORTED, "update_tool", detail="agy answered /usage as a prompt",
                            tool=LABEL, command=COMMAND)
    if reading is None and code is None:
        return shape.failed(ref, alias, shape.STATUS_NETWORK, "retry_later", detail="agy did not answer in time")
    if reading is None:
        return _classify_error(ref, alias, f"{stdout}\n{stderr}", code)
    if not reading:
        return shape.failed(ref, alias, shape.STATUS_UNSUPPORTED, "no_quota", detail="agy reported no quota")
    return shape.UsageSnapshot(ID, alias, ref.path, windows=reading)


def _classify_error(ref, alias, output: str, code) -> shape.UsageSnapshot:
    """Structured AGY_ERROR lines first, then signed-out wording; anything else is a parse error"""
    for line in output.splitlines():
        index = line.find(AGY_ERROR_PREFIX)
        payload = line[index + len(AGY_ERROR_PREFIX):].strip() if index >= 0 else ""
        try:
            error = base.as_dict(json.loads(payload)) if payload.startswith("{") else {}
        except ValueError:
            continue
        status, number = str(error.get("status") or "").upper(), error.get("error_code")
        if status == "UNAUTHENTICATED" or number == 401:
            return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "sign_in", tool=LABEL, command=COMMAND)
        if status == "PERMISSION_DENIED" or number == 403:
            return shape.failed(ref, alias, shape.STATUS_UNSUPPORTED, "no_quota", detail="account has no Antigravity quota")
        if status == "RESOURCE_EXHAUSTED" or number == 429:
            return shape.failed(ref, alias, shape.STATUS_RATE_LIMITED, "rate_limited", detail="HTTP 429")
        if isinstance(number, int) and 500 <= number < 600:
            return shape.failed(ref, alias, shape.STATUS_SERVER, "retry_later", detail=f"HTTP {number}")
    if NOT_ELIGIBLE_PHRASE in output.lower():
        return shape.failed(ref, alias, shape.STATUS_UNSUPPORTED, "verify_account", detail="account not eligible",
                            tool=LABEL, command=COMMAND)
    if any(phrase in output.lower() for phrase in SIGNED_OUT_PHRASES):
        return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "sign_in", tool=LABEL, command=COMMAND)
    exit_detail = f" (exit {code})" if code not in (0, None) else ""
    return shape.failed(ref, alias, shape.STATUS_PARSE_ERROR, "report_parse", detail=f"agy reported no quota{exit_detail}")


def _find_envelope(stdout: str, read):
    """First JSON line that `read` accepts (agy may print log noise around it)"""
    for line in stdout.splitlines():
        text = line.strip()
        if not text.startswith("{"):
            continue
        try:
            found = read(json.loads(text))
        except ValueError:
            continue
        if found is not None:
            return found
    return None


def _ran_model_turn(value) -> bool | None:
    value = base.as_dict(value)
    turns = value.get("num_turns")
    return True if (isinstance(turns, int) and turns > 0) or value.get("conversation_id") else None


def _usage_buckets(value) -> list[shape.Window] | None:
    """SUCCESS envelope with command.name usage > windows (disabled buckets are unmetered and skipped)"""
    value = base.as_dict(value)
    command = base.as_dict(value.get("command"))
    data = base.as_dict(command.get("data"))
    if value.get("status") != "SUCCESS" or command.get("name") != "usage" or not isinstance(data.get("groups"), list):
        return None
    buckets = []
    for group in data["groups"]:
        group = base.as_dict(group)
        group_name = str(group.get("name") or "").strip()
        for bucket in base.as_list(group.get("buckets")):
            bucket = base.as_dict(bucket)
            fraction = bucket.get("remaining_fraction")
            if bucket.get("disabled") is True or not bucket.get("id") or not isinstance(fraction, (int, float)):
                continue
            used = shape.to_percent(round((1 - fraction) * 100))
            buckets.append((str(bucket.get("window") or ""), shape.Window(
                f"bucket:{bucket['id']}", used, shape.parse_time(bucket.get("reset_time")),
                _bucket_label(group_name, str(bucket.get("name") or "")), shape.SCOPE_POOL)))
    if data["groups"] and not buckets:
        return None
    windows = []
    # five_hour / seven_day = the most constrained bucket of that length; still a pool, since other pools may have room
    for window_kind, common_name in WINDOW_MINUTES.items():
        same_length = [window for kind, window in buckets if kind == window_kind]
        if same_length:
            worst = max(same_length, key=lambda window: window.used_percent)
            windows.append(shape.Window(common_name, worst.used_percent, worst.resets_at, f"{window_kind} (most used pool)",
                                        shape.SCOPE_POOL))
    return windows + [window for _kind, window in buckets]


def _bucket_label(group_name: str, bucket_name: str) -> str:
    """"Gemini Models" + "Weekly Limit Remaining" > "Gemini weekly" (agy names say what is left, values are used)"""
    group = re.sub(r"(?:^|\s+)models$", "", group_name.strip(), flags=re.IGNORECASE).strip()
    window = re.sub(r"(?:\s+Limit)?\s+Remaining$", "", bucket_name.strip(), flags=re.IGNORECASE).strip()
    return f"{group} {window.lower()}".strip()
