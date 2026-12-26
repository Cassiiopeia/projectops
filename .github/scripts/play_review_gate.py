#!/usr/bin/env python3
"""Play upload gate: upload nothing that would restart a production review the app cannot afford to restart — stdlib only.

Saving anything new on Play while a review runs adds it to that review and starts it over, internal testing uploads
included. The Play workflows ask this script before building and again before uploading.
"android": {"wait_for_review": ...} in .github/config/store-deploy.json picks the rule:
  unset (default)  first release only: skip while nothing is published and the production review runs.
                   Unreadable state > warn and upload. Android review_policy replace > never skip
  true             strict: upload only when a release is published and none is in review; unreadable > skip
  false            off, no request

The state comes from the Play Developer API, applications.tracks.releases.list (releaseLifecycleState), a read that
opens no edit: https://developers.google.com/android-publisher/api-ref/rest/v3/applications.tracks.releases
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
import store_review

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


def decide_first_release(releases: list[dict]) -> tuple[bool, str]:
    """Production track releases > (may upload, why), when the repository set nothing: only a running first review stops it"""
    states = [str(release.get("releaseLifecycleState", "")).removeprefix(STATE_PREFIX) for release in releases]
    in_review = [state for state in states if state in REVIEW_STATES]
    if PUBLISHED in states:
        return True, "the app is published, a newer build may replace what is in review"
    if in_review:
        return False, f"the first production release is {in_review[0]} at Play"
    return True, "no production review is running"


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


def read_releases(section: dict, app_root: Path, releases_file: str | None) -> tuple[list[dict] | None, str]:
    """(production releases, "") or (None, why they could not be read)"""
    try:
        if releases_file:
            return json.loads(Path(releases_file).read_text(encoding="utf-8")).get("releases") or [], ""
        package_name = find_package_name(section, app_root)
        if not package_name:
            return None, "the package name was not found: set android.package_name in store-deploy.json"
        encoded = os.environ.get("GOOGLE_PLAY_SERVICE_ACCOUNT_JSON_BASE64", "")
        if not encoded:
            return None, "the secret GOOGLE_PLAY_SERVICE_ACCOUNT_JSON_BASE64 is empty"
        return fetch_production_releases(json.loads(base64.b64decode(encoded)), package_name), ""
    except Exception as error:  # noqa: BLE001 — the caller decides what an unreadable state means
        # The class and HTTP status only: an error text can carry key or token material
        status = getattr(error, "code", "")
        return None, f"the review state could not be read ({type(error).__name__}{f' {status}' if status else ''})"


def android_policy(version_file: str) -> str:
    """Store review policy of this Android run: the resolve step's answer, else version.yml"""
    chosen = os.environ.get("STORE_REVIEW_POLICY", "").strip()
    if chosen:
        return chosen
    try:
        text = Path(version_file).read_text(encoding="utf-8")
        return store_review.read_review_policy(text, "android") or store_review.DEFAULT_POLICY
    except (OSError, store_review.StoreReviewError):   # the resolve step reports a bad value
        return store_review.DEFAULT_POLICY


def gate_mode(section: dict, version_file: str) -> str:
    """strict | off | first-release"""
    setting = section.get(config.WAIT_FOR_REVIEW_KEY)
    if setting is True:
        return "strict"
    if setting is False or android_policy(version_file) == "replace":
        return "off"
    return "first-release"


def judge(mode: str, releases: list[dict] | None, unread_reason: str) -> tuple[bool, str]:
    """(may upload, why) under a mode. Unreadable: strict waits, first-release goes on"""
    if releases is None:
        return mode != "strict", unread_reason
    return decide(releases) if mode == "strict" else decide_first_release(releases)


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
    mode = gate_mode(section, args.version_file)
    releases, unread_reason = read_releases(section, Path(args.app_root), args.releases_file)
    can_upload, reason = judge(mode, releases, unread_reason)
    outcome = "upload" if can_upload or mode == "off" else "skip before building and uploading"
    lines = ["### Play review state (read only, nothing is uploaded)",
             f"- Rule: {mode} (`android.{config.WAIT_FOR_REVIEW_KEY}`, review_policy)",
             f"- Read from Play: {reason}",
             f"- A Play workflow run now would: **{outcome}**"]
    lines += [f"  - production release `{release.get('releaseName', '?')}`: "
              f"{str(release.get('releaseLifecycleState', '?')).removeprefix(STATE_PREFIX)}" for release in releases or []]
    _append("GITHUB_STEP_SUMMARY", "\n".join(lines))
    print("\n".join(lines))
    return 0


def check(args) -> int:
    section = _android_section(args.file)
    if section is None:
        return 1
    mode = gate_mode(section, args.version_file)
    if mode == "off":
        _report(True, [])
        return 0
    if os.environ.get("FORCE_UPLOAD_DURING_REVIEW", "").strip().lower() == "true":
        print(f"::warning title=Play review gate skipped::{FORCE_INPUT} is on. An upload during a review restarts it.")
        _report(True, [f"### Play upload forced", f"`{FORCE_INPUT}` is on: the review state was not checked."])
        return 0
    releases, unread_reason = read_releases(section, Path(args.app_root), args.releases_file)
    can_upload, reason = judge(mode, releases, unread_reason)
    if can_upload:
        if releases is None:
            print(f"::warning title=Play review state not read::{reason}. Uploading; a running first review would restart.")
        _report(True, ["### Play review gate: upload", f"Reason: {reason}."])
        return 0
    print(f"::warning title=Play upload skipped::Waiting for the Play review: {reason}. Nothing was uploaded.")
    _report(False, [
        "### Skipped: waiting for the Play review",
        f"Reason: {reason}. Nothing was uploaded, so a running review is not restarted.",
        "",
        "How this ends:",
        "- By itself: the next run uploads once the review is over" + (" and a release is published." if mode == "strict" else "."),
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
        command.add_argument("--version-file", default="version.yml")
        command.add_argument("--releases-file", help="dry run: read a saved releases.list answer instead of calling Play")
        command.set_defaults(func=func)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main())
