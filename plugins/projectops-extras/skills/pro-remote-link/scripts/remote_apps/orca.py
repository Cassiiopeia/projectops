"""Orca adapter (tunnel): find Orca Web on this computer, the live quick tunnel for it, and the web link for that tunnel
The link comes from the saved pairing code, or from `orca pair` when none is saved. Port, page, title and the CLI
location mirror harness/orca.md; when Orca changes them, update both
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
from pathlib import Path

from tunnel import links, probe, processes

NAME = "orca"
CONNECTION = "tunnel"
# Orca Web built-in server (harness/orca.md "Where Orca Web listens")
ORCA_WEB_PORT = 6768
ORCA_WEB_PATH = "/web-index.html"
ORCA_WEB_TITLE = "Orca Web"
# Env override for an install folder the candidates below miss (full path to the orca CLI)
CLI_OVERRIDE_ENV = "PROJECTOPS_ORCA_CLI"
CLI_TIMEOUT_SECONDS = 30
# orca://pair?code=<base64 JSON>, bare or percent-encoded inside a web link
PAIRING_PATTERN = re.compile(r"orca://pair\?code=([A-Za-z0-9+/_=-]+)")


def _is_orca_web(port: int) -> bool:
    return probe.local_page(port, "/")["title"] == ORCA_WEB_TITLE


def find_port() -> int | None:
    """Orca Web port: the known port first, then every port the orca process listens on"""
    if _is_orca_web(ORCA_WEB_PORT):
        return ORCA_WEB_PORT
    for port in processes.listening_ports_of(NAME):
        if port != ORCA_WEB_PORT and _is_orca_web(port):
            return port
    return None


def inspect() -> dict:
    """Running (Orca Web answers locally) > reachable (a live tunnel for that port answers from outside)"""
    port = find_port()
    tunnel = processes.live_tunnel(port) if port else None
    is_reachable = probe.check(tunnel["url"], ORCA_WEB_PATH)["answers"] if tunnel else False
    if port is None:
        next_step = "start Orca desktop (harness/orca.md 'If Orca is not running')"
    else:
        next_step = f"open --port {port} --path {ORCA_WEB_PATH}, then link get --app orca --url <url>"
    return {"is_running": port is not None, "port": port, "path": ORCA_WEB_PATH,
            "tunnel_url": tunnel["url"] if tunnel else None, "is_reachable": is_reachable,
            "has_saved_link": links.load(NAME) is not None, "next": next_step}


def _bundled_cli_candidates() -> list[Path]:
    """CLI shipped inside the desktop app, per OS (harness/orca.md 'Where the CLI is')"""
    if sys.platform == "darwin":
        return [Path("/Applications/Orca.app/Contents/Resources/bin/orca"),
                Path.home() / "Applications/Orca.app/Contents/Resources/bin/orca"]
    if sys.platform.startswith("win"):
        roots = [str(Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Programs"),
                 os.environ.get("ProgramFiles") or r"C:\Program Files"]
        return [Path(root) / "Orca" / "resources" / "bin" / "orca.exe" for root in roots]
    return [Path("/opt/Orca/resources/bin/orca")]


def find_cli() -> str | None:
    """Orca CLI path: env override > app bundle > PATH. On Linux PATH is skipped: `orca` there is usually the screen reader"""
    override = os.environ.get(CLI_OVERRIDE_ENV, "").strip()
    if override and Path(override).is_file():
        return override
    bundled = next((str(path) for path in _bundled_cli_candidates() if path.is_file()), None)
    if bundled or sys.platform.startswith("linux"):
        return bundled
    return shutil.which("orca")


def new_pairing_code(host: str) -> tuple[str | None, str | None]:
    """(orca://pair?code=..., None) from the running Orca, or (None, reason). Reuses Orca's unused offer if there is one"""
    cli = find_cli()
    if not cli:
        return None, "Orca CLI not found"
    try:
        completed = subprocess.run([cli, "pair", "--mobile", "--address", host, "--json"], capture_output=True,
                                   stdin=subprocess.DEVNULL, cwd=str(Path.home()), timeout=CLI_TIMEOUT_SECONDS,
                                   encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError) as error:
        return None, f"{type(error).__name__}: {error}"
    try:
        answer = json.loads(completed.stdout or "")
    except ValueError:
        answer = None
    pairing_url = ((answer or {}).get("result") or {}).get("pairingUrl") if isinstance(answer, dict) else None
    if completed.returncode != 0 or not pairing_url:
        return None, (completed.stderr or completed.stdout or f"exit {completed.returncode}").strip()[:300]
    return pairing_url, None


def _decode(code: str) -> tuple[dict, bool, bool] | None:
    """(JSON, was url-safe, had padding) of a pairing code. None if it is not base64 JSON"""
    is_url_safe = "-" in code or "_" in code
    decoder = base64.urlsafe_b64decode if is_url_safe else base64.b64decode
    try:
        data = json.loads(decoder(code + "=" * (-len(code) % 4)).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return (data, is_url_safe, code.endswith("=")) if isinstance(data, dict) else None


def web_link(saved: str, host: str) -> str | None:
    """Web link for the tunnel host from a pairing code or an earlier web link: endpoint > wss://host, page on host.
    None if no pairing code with an endpoint is inside (the caller falls back to swapping the host)"""
    match = PAIRING_PATTERN.search(urllib.parse.unquote(saved))
    decoded = _decode(match.group(1)) if match else None
    if decoded is None or "endpoint" not in decoded[0]:
        return None
    data, is_url_safe, is_padded = decoded
    # Through the tunnel the browser dials the tunnel host over TLS on 443, whatever LAN address Orca advertised
    data["endpoint"] = f"wss://{host}"
    raw = json.dumps(data, separators=(",", ":")).encode("utf-8")
    code = (base64.urlsafe_b64encode(raw) if is_url_safe else base64.b64encode(raw)).decode("ascii")
    code = code if is_padded else code.rstrip("=")
    pairing = urllib.parse.quote(f"orca://pair?code={code}", safe="")
    return f"https://{host}{ORCA_WEB_PATH}#pairing={pairing}"


def pairing_scope(saved: str) -> str | None:
    """`scope` field of the pairing code inside a saved code or link, None when it cannot be read"""
    match = PAIRING_PATTERN.search(urllib.parse.unquote(saved))
    decoded = _decode(match.group(1)) if match else None
    scope = decoded[0].get("scope") if decoded else None
    return scope if isinstance(scope, str) else None


def tunnel_link(host: str, should_pair_again: bool) -> dict:
    """Link for the tunnel host: the saved pairing (or a new one from `orca pair`, saved for next time) as a web link"""
    saved = None if should_pair_again else links.load(NAME)
    source = "saved"
    if saved is None:
        saved, reason = new_pairing_code(host)
        if saved is None:
            return {"ok": False, "code": "pair_failed" if find_cli() else "no_saved_link",
                    "summary": f"`orca pair` gave no pairing code ({reason})" + ("" if should_pair_again else " and none is saved"),
                    "next": "follow harness/orca.md 'Getting a pairing code by hand', save it with "
                            "`TUNNEL_LINK='<code>' ... link save --app orca`, then link get again"}
        links.save(NAME, saved)
        source = "orca_cli"
    link = web_link(saved, host)
    if link is None:
        link, replaced = links.retarget(saved, host)
        if replaced == 0:
            return {"ok": False, "code": "host_not_found",
                    "summary": "the saved Orca link has no pairing code or tunnel address (the format may have changed)",
                    "next": "run link get again with --pair-again for a new pairing; if that fails, follow the harness"}
    answer = {"link": link, "source": source,
              "summary": f"Orca web link for {host} ({'new pairing from orca pair' if source == 'orca_cli' else 'saved pairing'})"}
    scope = pairing_scope(saved)
    if scope == "mobile":
        answer["warning"] = ("this pairing code has scope `mobile`: a browser opened through it may say the code grants limited "
                             "(mobile) access. Each link is meant for one browser and expires about an hour after it is made")
        answer["next"] = ("if the page refuses it, create a browser link in Orca (Settings > Remote Orca servers > This computer > "
                          "Share > Custom address wss://<tunnel host> > Create link) and save it with link save --app orca; "
                          "see harness/orca.md 'Troubleshooting'")
    return answer
