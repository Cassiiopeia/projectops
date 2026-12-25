#!/usr/bin/env python3
"""Play upload gate: upload nothing while the first production release is unreleased or a production review runs — stdlib only.

Saving anything new on Play while a review runs adds it to that review and starts it over, internal testing uploads
included. With "android": {"wait_for_review": true} in .github/config/store-deploy.json the Play workflows ask this
script before building and again before uploading. Off (the default) it makes no request and changes nothing.

The state comes from the Play Developer API, applications.tracks.releases.list (releaseLifecycleState), a read that
opens no edit: https://developers.google.com/android-publisher/api-ref/rest/v3/applications.tracks.releases
  a release IN_REVIEW or QUEUED > wait    a PUBLISHED release and none in review > upload
  nothing published yet > wait            anything unreadable or unknown > wait
A store listing or declaration change in review without a release is not reported by that API.

  python3 .github/scripts/play_review_gate.py check | state [--app-root .] [--releases-file fake.json]
Env: GOOGLE_PLAY_SERVICE_ACCOUNT_JSON_BASE64, ANDROID_PACKAGE_NAME (optional), FORCE_UPLOAD_DURING_REVIEW,
     GITHUB_OUTPUT and GITHUB_STEP_SUMMARY. Waiting is a success (exit 0) with proceed=false.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

import store_deploy_config as config

API_ROOT = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications"
TOKEN_URI = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/androidpublisher"
REQUEST_TIMEOUT_SECONDS = 30
TOKEN_LIFETIME_SECONDS = 600

STATE_PREFIX = "RELEASE_LIFECYCLE_STATE_"
PUBLISHED = "PUBLISHED"
# Sent for review, or waiting behind the one in review
REVIEW_STATES = ("IN_REVIEW", "QUEUED")
KNOWN_STATES = REVIEW_STATES + (PUBLISHED, "DRAFT", "NOT_SENT_FOR_REVIEW", "APPROVED_NOT_PUBLISHED", "NOT_APPROVED")

FORCE_INPUT = "force_upload_during_review"


def decide(releases: list[dict]) -> tuple[bool, str]:
    """Production track releases > (may upload, why)."""
    states = [str(release.get("releaseLifecycleState", "")).removeprefix(STATE_PREFIX) for release in releases]
    unknown = sorted({state or "missing" for state in states if state not in KNOWN_STATES})
    in_review = [state for state in states if state in REVIEW_STATES]
    if in_review:
        return False, f"a production release is {in_review[0]} at Play"
    if unknown:
        return False, f"Play reported a release state this script does not know ({', '.join(unknown)})"
    if PUBLISHED in states:
        return True, "a production release is published and none is in review"
    seen = f" (production releases: {', '.join(states)})" if states else ""
    return False, f"the app has no published production release yet{seen}"


def _base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _sign_rs256(message: bytes, private_key: str) -> bytes:
    """openssl signs: the standard library has no RSA."""
    with tempfile.TemporaryDirectory() as folder:
        key_path = Path(folder) / "key.pem"
        key_path.touch(mode=0o600)
        key_path.write_text(private_key, encoding="ascii")
        return subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key_path)], input=message,
                              capture_output=True, check=True, timeout=REQUEST_TIMEOUT_SECONDS).stdout


def _read_json(request: urllib.request.Request) -> dict:
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return json.loads(response.read().decode("utf-8") or "{}")


def fetch_production_releases(account: dict, package_name: str) -> list[dict]:
    """Service account > access token > releases of the production track."""
    now = int(time.time())
    header = _base64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = _base64url(json.dumps({"iss": account["client_email"], "scope": SCOPE, "aud": TOKEN_URI,
                                    "iat": now, "exp": now + TOKEN_LIFETIME_SECONDS}).encode())
    signature = _base64url(_sign_rs256(f"{header}.{claims}".encode("ascii"), account["private_key"]))
    form = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                   "assertion": f"{header}.{claims}.{signature}"}).encode("ascii")
    token = _read_json(urllib.request.Request(TOKEN_URI, data=form))["access_token"]
    url = f"{API_ROOT}/{urllib.parse.quote(package_name, safe='')}/tracks/production/releases"
    answer = _read_json(urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"}))
    return answer.get("releases") or []


# Files that name the package, in the order tried: (path under the app root, pattern)
PACKAGE_SOURCES = (
    ("android/fastlane/Fastfile.playstore", r"""package_name:\s*["']([\w.]+)["']"""),
    ("android/fastlane/Appfile", r"""package_name[\s(]+["']([\w.]+)["']"""),
    ("android/app/build.gradle.kts", r"""applicationId\s*=?\s*["']([\w.]+)["']"""),
    ("android/app/build.gradle", r"""applicationId\s*=?\s*["']([\w.]+)["']"""),
    ("app.json", r""""package"\s*:\s*"([\w.]+)\""""),
)


def find_package_name(section: dict, app_root: Path) -> str | None:
    """ANDROID_PACKAGE_NAME > android.package_name of store-deploy.json > the project files."""
    named = os.environ.get("ANDROID_PACKAGE_NAME", "").strip() or str(section.get("package_name") or "").strip()
    if named:
        return named
    for relative_path, pattern in PACKAGE_SOURCES:
        path = app_root / relative_path
        if path.is_file():
            match = re.search(pattern, path.read_text(encoding="utf-8", errors="replace"))
            if match:
                return match.group(1)
    return None


def read_state(section: dict, app_root: Path, releases_file: str | None) -> tuple[bool, str, list[dict]]:
    """(may upload, why, production releases). Every failure to read is a reason to wait."""
    try:
        if releases_file:
            releases = json.loads(Path(releases_file).read_text(encoding="utf-8")).get("releases") or []
            return (*decide(releases), releases)
        package_name = find_package_name(section, app_root)
        if not package_name:
            return False, "the package name was not found: set android.package_name in store-deploy.json", []
        encoded = os.environ.get("GOOGLE_PLAY_SERVICE_ACCOUNT_JSON_BASE64", "")
        if not encoded:
            return False, "the secret GOOGLE_PLAY_SERVICE_ACCOUNT_JSON_BASE64 is empty", []
        releases = fetch_production_releases(json.loads(base64.b64decode(encoded)), package_name)
        return (*decide(releases), releases)
    except Exception as error:  # noqa: BLE001 — unreadable state must not upload
        # The class and HTTP status only: an error text can carry key or token material
        status = getattr(error, "code", "")
        return False, f"the review state could not be read ({type(error).__name__}{f' {status}' if status else ''})", []


def _append(variable: str, text: str) -> None:
    path = os.environ.get(variable)
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")


def _report(can_upload: bool, lines: list[str]) -> None:
    _append("GITHUB_OUTPUT", f"proceed={'true' if can_upload else 'false'}")
    if lines:
        _append("GITHUB_STEP_SUMMARY", "\n".join(lines))
        print("\n".join(lines))


def _android_section(path: str) -> dict | None:
    """android section of store-deploy.json, None after reporting a config error."""
    try:
        data = config.load(path)
        config.resolve(data, "android")
    except config.ConfigError as error:
        print(f"::error title=store-deploy.json config error::{error}")
        return None
    return (data or {}).get("android") or {}


def state(args) -> int:
    """Read only: what Play reports and what a Play workflow run would do now. Never writes proceed for an upload."""
    section = _android_section(args.file)
    if section is None:
        return 1
    is_on = section.get(config.WAIT_FOR_REVIEW_KEY) is True
    can_upload, reason, releases = read_state(section, Path(args.app_root), args.releases_file)
    outcome = "upload" if can_upload or not is_on else "skip before building and uploading"
    lines = ["### Play review state (read only, nothing is uploaded)",
             f"- `android.{config.WAIT_FOR_REVIEW_KEY}`: {'on' if is_on else 'off'}",
             f"- Read from Play: {reason}",
             f"- A Play workflow run now would: **{outcome}**"]
    lines += [f"  - production release `{release.get('releaseName', '?')}`: "
              f"{str(release.get('releaseLifecycleState', '?')).removeprefix(STATE_PREFIX)}" for release in releases]
    _append("GITHUB_STEP_SUMMARY", "\n".join(lines))
    print("\n".join(lines))
    return 0


def check(args) -> int:
    section = _android_section(args.file)
    if section is None:
        return 1
    if section.get(config.WAIT_FOR_REVIEW_KEY) is not True:
        # No answer yet (an explicit false is one): say once what the default does
        if config.WAIT_FOR_REVIEW_KEY not in section:
            print(f"::notice title=Play review guard is off::android.{config.WAIT_FOR_REVIEW_KEY} is not set in "
                  f"{config.DEFAULT_PATH}: an upload during a production review restarts that review.")
        _report(True, [])
        return 0
    if os.environ.get("FORCE_UPLOAD_DURING_REVIEW", "").strip().lower() == "true":
        print(f"::warning title=Play review gate skipped::{FORCE_INPUT} is on. An upload during a review restarts it.")
        _report(True, [f"### Play upload forced", f"`{FORCE_INPUT}` is on: the review state was not checked."])
        return 0
    can_upload, reason, _ = read_state(section, Path(args.app_root), args.releases_file)
    if can_upload:
        _report(True, ["### Play review gate: upload", f"Reason: {reason}."])
        return 0
    print(f"::warning title=Play upload skipped::Waiting for the first production review: {reason}. Nothing was uploaded.")
    _report(False, [
        "### Skipped: waiting for the Play review",
        f"Reason: {reason}. Nothing was uploaded, so a running review is not restarted.",
        "",
        "How this ends:",
        "- By itself: the next run uploads once Play reports a published production release and none in review.",
        f"- Once, now: run this workflow by hand with `{FORCE_INPUT}` on (this restarts a running review).",
        f"- For good: set `android.{config.WAIT_FOR_REVIEW_KEY}` to false in `{config.DEFAULT_PATH}`.",
    ])
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name, func, description in (("check", check, "write proceed=true|false to GITHUB_OUTPUT"),
                                    ("state", state, "read only report: what Play says and what a run would do")):
        command = sub.add_parser(name, help=description)
        command.add_argument("--file", default=config.DEFAULT_PATH)
        command.add_argument("--app-root", default=".")
        command.add_argument("--releases-file", help="dry run: read a saved releases.list answer instead of calling Play")
        command.set_defaults(func=func)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main())
