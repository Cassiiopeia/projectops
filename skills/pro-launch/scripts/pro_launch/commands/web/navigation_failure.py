"""Why a navigation failed — shared by `web open` and `web goto`: certificate, stuck browser, service worker, kept rules."""
from __future__ import annotations

import socket
from urllib.parse import urlsplit

from pro_launch.runtime import ego_engine

# Limit (seconds) for checking that the host answers outside the browser
_HOST_CHECK_TIMEOUT_SECONDS = 3


def _cert_hint(msg: str) -> str | None:
    """For self-signed or private certificates, explain the fix. Most internal servers hit this."""
    if "ERR_CERT" in msg or "ERR_SSL" in msg:
        return ("Blocked by a private/self-signed certificate — run web close, then reopen with "
                "`web open --ignore-cert-errors --url ...` (test servers only; applies to a fresh launch)")
    return None


def _host_answers(url: str | None) -> bool:
    """TCP connect to the URL's host, outside the browser. False for non-web URLs."""
    parts = urlsplit(url or "")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        address = (parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
        with socket.create_connection(address, _HOST_CHECK_TIMEOUT_SECONDS):
            return True
    except (OSError, ValueError):
        return False


def _has_service_worker(page, url: str | None) -> bool:
    """A running service worker of the URL's origin. Asked from the browser, so a stuck page does not block it"""
    parts = urlsplit(url or "")
    try:
        session = page.context.browser.new_browser_cdp_session()
        targets = session.send("Target.getTargets")["targetInfos"]
        session.detach()
    except Exception:
        return False
    return any(target.get("type") == "service_worker" and urlsplit(target.get("url", ""))[:2] == parts[:2]
               for target in targets)


def ego_lite_note() -> dict:
    """Field saying Ego Lite is installed but not what web open drives. Empty without it (no probe: that can open a window)"""
    if not ego_engine.find_ego_browser_command():
        return {}
    return {"ego_lite": "Installed. web open drives its own browser; --engine ego drives Ego Lite with the person's own logins"}


def goto_failure(error: Exception, url: str | None, state: dict, page) -> dict:
    """goto_failed result. On a timeout, later (more specific) causes replace the hint and next of earlier ones"""
    failure = {"ok": False, "code": "goto_failed", "error": str(error)[:300],
               "hint": _cert_hint(str(error)) or "Check that the URL is right and the server is up"}
    if "Timeout" in str(error):
        # A reachable host points at the browser or its profile, not the site
        if _host_answers(url):
            failure.update({
                "host_reachable": True,
                "hint": "The host answers outside the browser, so the browser or its profile is stuck: look for a system "
                        "dialog waiting on screen (macOS keychain prompt), or compare with another profile",
                "next": "web close  # then web open the same URL with --profile repo; if that loads, the profile is the cause"})
        if _has_service_worker(page, url):
            failure.update({
                "service_worker": True,
                "hint": "A service worker of this site is running and may never answer the page request",
                "next": f'web open --url "{url}" --no-service-workers  # loads the page past the service worker'})
        rules = state.get("routes") or []
        if rules:
            matches = ", ".join(str(rule.get("match")) for rule in rules)[:120]
            failure.update({
                "route_rules": len(rules),
                "hint": f"{len(rules)} response override rule(s) are active ({matches}); a delay holds every matching "
                        "request, for every session sharing this profile",
                "next": "web route --clear  # then run the failed command again"})
    note = ego_lite_note()
    if note and url:
        failure["next"] = (f"{failure['next']}. " if failure.get("next") else "") + (
            "Another way is Ego Lite, but ask the user first: this opens the page with their own logins in Ego Lite. "
            f'Only after a yes: web open --url "{url}" --engine ego --confirm-own-logins')
    failure.update(note)
    return failure
