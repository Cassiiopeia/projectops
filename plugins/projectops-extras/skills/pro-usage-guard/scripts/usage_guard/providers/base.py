"""Provider contract and the helpers every provider shares: HTTP, macOS keychain, JSON files, JWT claims
Contract (one module per provider): ID, LABEL, discover(), locate_credential(ref), fetch(ref, alias).
Tokens stay inside fetch(): helpers return them to the caller only and never print, log or raise them.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from .. import snapshot as shape

HTTP_TIMEOUT_SECONDS = 15
KEYCHAIN_TIMEOUT_SECONDS = 5
# Cap on Retry-After so a hostile header cannot hide usage for days
MAX_RETRY_AFTER_SECONDS = 24 * 3600
# Response bodies over this size are not usage answers
MAX_BODY_BYTES = 2 * 1024 * 1024


@dataclass
class HttpAnswer:
    status: int                  # 0 = request did not complete
    body: str
    retry_after: str | None
    error: str | None = None     # transport error text (never contains request headers)

    def json(self):
        """Parsed body, or None when it is not JSON (HTML error pages included)"""
        text = self.body.strip()
        if not text or text.startswith("<"):
            return None
        try:
            return json.loads(text)
        except ValueError:
            return None


class _StripAuthRedirect(urllib.request.HTTPRedirectHandler):
    """Never forward the bearer token to a redirect target"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.headers.pop("Authorization", None)
            new.unredirected_hdrs.pop("Authorization", None)
        return new


_OPENER = urllib.request.build_opener(_StripAuthRedirect)


def http_request(url: str, headers: dict, method: str = "GET", body: bytes | None = None) -> HttpAnswer:
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with _OPENER.open(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            return HttpAnswer(response.status, _read_body(response), response.headers.get("Retry-After"))
    except urllib.error.HTTPError as error:
        return HttpAnswer(error.code, _read_body(error), error.headers.get("Retry-After") if error.headers else None)
    except (urllib.error.URLError, OSError, ValueError) as error:
        reason = getattr(error, "reason", error)
        return HttpAnswer(0, "", None, error=f"{type(error).__name__}: {reason}"[:200])


def _read_body(response) -> str:
    try:
        return response.read(MAX_BODY_BYTES).decode("utf-8", errors="replace")
    except OSError:
        return ""


def retry_at_from(header: str | None, now: datetime | None = None) -> datetime | None:
    """Retry-After (seconds or HTTP date) > UTC moment, capped at one day"""
    if not header:
        return None
    now = now or datetime.now(timezone.utc)
    try:
        seconds = float(header)
    except ValueError:
        try:
            moment = parsedate_to_datetime(header)
        except (TypeError, ValueError):
            return None
        seconds = (moment - now).total_seconds()
    seconds = max(0.0, min(seconds, MAX_RETRY_AFTER_SECONDS))
    return now + timedelta(seconds=seconds)


def error_message_of(answer: HttpAnswer) -> str:
    """Server-provided error.message, else "HTTP <status>" (bodies are never echoed whole)"""
    data = answer.json()
    if isinstance(data, dict):
        error = data.get("error")
        message = error.get("message") if isinstance(error, dict) else error if isinstance(error, str) else None
        if isinstance(message, str) and message.strip():
            return message.strip()[:200]
    return f"HTTP {answer.status}"


def run_command(arguments: list[str], timeout_seconds: float, env: dict | None = None,
                cwd: str | None = None) -> tuple[int | None, str, str]:
    """(exit code or None on timeout/missing, stdout, stderr); output decoded with replacement, never raised"""
    try:
        completed = subprocess.run(arguments, capture_output=True, encoding="utf-8", errors="replace",
                                   timeout=timeout_seconds, env=env, cwd=cwd, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return None, "", "timeout"
    except OSError as error:
        return None, "", f"{type(error).__name__}"
    return completed.returncode, completed.stdout or "", completed.stderr or ""


def is_macos() -> bool:
    return sys.platform == "darwin"


def keychain_secret(service: str, account: str | None = None) -> str | None:
    """Password of a macOS keychain item (security -w), or None. The value goes to the caller only"""
    if not is_macos():
        return None
    arguments = ["security", "find-generic-password", "-w", "-s", service]
    if account:
        arguments[2:2] = ["-a", account]
    code, stdout, _stderr = run_command(arguments, KEYCHAIN_TIMEOUT_SECONDS)
    return stdout.strip() or None if code == 0 else None


def keychain_item_exists(service: str, account: str | None = None) -> bool | None:
    """Attribute-only lookup (no -w, raises no dialog). True, False, or None when the keychain did not answer"""
    if not is_macos():
        return False
    arguments = ["security", "find-generic-password", "-s", service] + (["-a", account] if account else [])
    code, _stdout, _stderr = run_command(arguments, KEYCHAIN_TIMEOUT_SECONDS)
    if code == 0:
        return True
    # 44 = errSecItemNotFound; anything else (locked, denied, timeout) is unknown
    return False if code == 44 else None


def read_json_file(path: str | Path):
    try:
        return json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def jwt_claims(token: str | None) -> dict:
    """Payload of a JWT decoded locally (no signature check, used only for exp and plan claims)"""
    try:
        payload = (token or "").split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except (IndexError, ValueError):
        return {}
    return claims if isinstance(claims, dict) else {}


def home() -> Path:
    return Path.home()


def env_value(name: str) -> str | None:
    value = os.environ.get(name)
    return value if value and value.strip() else None


def path_text(path: Path | str) -> str:
    return str(Path(path).expanduser())


def as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def as_list(value) -> list:
    return value if isinstance(value, list) else []


def classify_http_failure(ref, alias: str, answer: HttpAnswer, tool: str, command: str):
    """Shared mapping for simple bearer-token providers: 401/403 stale, 429 rate limited, 5xx/other server, 0 network"""
    if answer.status == 0:
        return shape.failed(ref, alias, shape.STATUS_NETWORK, "retry_later", detail=answer.error)
    if answer.status in (401, 403):
        return shape.failed(ref, alias, shape.STATUS_STALE_TOKEN, "open_tool", detail=f"HTTP {answer.status}",
                            tool=tool, command=command)
    if answer.status == 429:
        return shape.failed(ref, alias, shape.STATUS_RATE_LIMITED, "rate_limited", detail="HTTP 429",
                            retry_at=retry_at_from(answer.retry_after))
    return shape.failed(ref, alias, shape.STATUS_SERVER, "retry_later", detail=f"HTTP {answer.status}")


def single_profile(provider: str, path: Path | str | None, name: str, source: str = "auto", note: str | None = None):
    """ProfileRef for a provider with one login per machine; alias <provider>:<folder or store name>"""
    text = str(Path(path).expanduser()) if path else None
    return shape.ProfileRef(provider, text, f"{provider}:{name}", source=source, note=note)


def env_token_profiles(provider: str, names: tuple) -> list:
    """First set token variable among names > one env profile (note = the variable name), else []"""
    name = next((candidate for candidate in names if env_value(candidate)), None)
    return [single_profile(provider, None, f"env:{name}", note=name)] if name else []


def is_env_profile(ref, names: tuple) -> bool:
    return ref.note in names

