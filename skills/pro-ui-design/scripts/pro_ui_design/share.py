"""share command: sample data check > quick tunnel to the mockup server > verify the key is required and accepted"""
from __future__ import annotations

import re
import time
from pathlib import Path

from common.emit import emit
from common.redact import BUSINESS_NO_RE, EMAIL_RE, PHONE_RE, RRN_RE, TOKEN_RE

from pro_ui_design import outside_link
from pro_ui_design.session import Session, find_session
from pro_ui_design.session_commands import read_server_state
from pro_ui_design.tunnel import opening, probe

VERIFY_ATTEMPTS = 5
VERIFY_RETRY_SECONDS = 3
# Text files a viewer can be served; images cannot be checked mechanically
SCANNED_SUFFIXES = (".html", ".css", ".js", ".json", ".svg", ".txt", ".md")
# Values that are obviously made up: reserved example domains and the usual placeholder phone numbers
SAMPLE_EMAIL_PATTERN = re.compile(r"@(?:[\w-]+\.)*(?:example\.(?:com|org|net)|[\w-]+\.(?:test|example|invalid))$", re.IGNORECASE)
SAMPLE_PHONE_PATTERN = re.compile(r"^01\d-?(?:0000-?\d{4}|1234-?5678)$")
PERSONAL_PATTERNS = (("email", EMAIL_RE, SAMPLE_EMAIL_PATTERN), ("phone", PHONE_RE, SAMPLE_PHONE_PATTERN),
                     ("resident number", RRN_RE, None), ("business number", BUSINESS_NO_RE, None), ("token", TOKEN_RE, None))


def find_real_data(screens_dir: Path) -> list[dict]:
    """Files holding values that look real: [{file, kinds}]. Values themselves are never returned"""
    findings = []
    for path in sorted(screens_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SCANNED_SUFFIXES:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        kinds = [kind for kind, pattern, sample in PERSONAL_PATTERNS
                 if any(not (sample and sample.search(match.group(0))) for match in pattern.finditer(text))]
        if kinds:
            findings.append({"file": path.relative_to(screens_dir).as_posix(), "kinds": kinds})
    return findings


def _fail(code: str, summary: str, next_step: str, **details) -> int:
    return emit({"ok": False, "code": code, "summary": summary, "next": next_step, **details})


def _verify(outside_url: str, session: Session) -> dict:
    """With the key: 302 (accepted). Without it: 403 (nobody else gets in). Retried: a new tunnel drops some requests"""
    for attempt in range(VERIFY_ATTEMPTS):
        with_key = probe.check(outside_url, f"/?key={session.key}")["status"]
        without_key = probe.check(outside_url, "/")["status"]
        is_verified = with_key == 302 and without_key == 403
        if is_verified or attempt == VERIFY_ATTEMPTS - 1:
            break
        time.sleep(VERIFY_RETRY_SECONDS)
    return {"status_with_key": with_key, "status_without_key": without_key, "is_verified": is_verified}


def cmd_share(args) -> int:
    session = find_session(Path(args.root).resolve(), args.title)
    if session is None:
        return _fail("no_session", "No mockup session for this project", "ui_design_cli.py start --title <screen name>")
    state = read_server_state(session)
    if state is None:
        return _fail("server_stopped", "The mockup server is not running",
                     f"ui_design_cli.py start --title \"{session.title}\", then share again")
    if not state["screens"]:
        return _fail("no_mockup", "There is no mockup to show yet", "Write a mockup into screens_dir, then share again")
    findings = find_real_data(session.screens_dir)
    if findings:
        return _fail("not_sample_data", "Mockup files hold values that look real; nothing was opened",
                     "Replace them with sample values (user@example.com, 010-0000-0000), then share again", findings=findings)
    opened = opening.open_tunnel(session.port, f"/?key={session.key}", install_answer=args.install,
                                 on_url=lambda url: outside_link.write(session.state_dir, url, session.port))
    if opened.get("ok") is False:
        outside_link.close(session.state_dir)
        if opened["code"] == "install_declined":
            opened["next"] = ("Do not ask again. Show captures instead: capture, open the image with Read. "
                              "Run share --install yes only if the user now asks for the outside address")
        return emit(opened)
    checked = _verify(opened["url"], session)
    if not checked["is_verified"]:
        outside_link.close(session.state_dir)
        return _fail("outside_link_not_verified", "The outside address did not answer as expected, so it was closed",
                     "Run share again in a minute, or show captures", **checked)
    return emit({"local_url": session.url, "outside_url": f"{opened['url']}/?key={session.key}", **checked,
                 "installed_cloudflared": opened.get("installed_cloudflared"),
                 "local_dns_ready": opened["local_dns_ready"],
                 "summary": "Local and outside addresses are ready",
                 "next": ("Give the user both addresses: this computer (local_url) and opens from outside (outside_url). "
                          "Do not post outside_url anywhere. It closes on decide or stop")})
