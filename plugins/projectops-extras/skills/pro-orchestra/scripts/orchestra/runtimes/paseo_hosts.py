"""Paseo hosts through the Paseo CLI: the machines its daemon can reach, registering one from a pairing link
A pairing link is a key to a computer: no function here returns, prints or stores one, also not inside an error text
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional, Union

# Paseo sets this in the sessions it starts: the full path of its CLI
CLI_ENV = "PASEO_CLI"
CLI_NAME = "paseo"
CLI_TIMEOUT_SECONDS = 40
STATUS_ONLINE = "online"
# https://app.paseo.sh/#offer=<base64url of a JSON object with serverId>; nothing else reaches the command line
PAIRING_LINK_PATTERN = re.compile(r"https://[A-Za-z0-9.-]+/#offer=([A-Za-z0-9_-]+={0,2})")
HIDDEN_LINK = "#offer=<hidden>"
ERROR_MAX_CHARACTERS = 200
MACOS_CLI = "/Applications/Paseo.app/Contents/Resources/bin/paseo"
WINDOWS_CLI = r"C:\Program Files\Paseo\resources\bin\paseo.cmd"
# Below %LOCALAPPDATA%
WINDOWS_USER_CLI = r"\Programs\Paseo\resources\bin\paseo.cmd"
LINUX_CLI = "/opt/Paseo/resources/bin/paseo"


def cli_path() -> Optional[str]:
    """The session's own CLI > PATH > the copy inside the desktop app"""
    from_session = os.environ.get(CLI_ENV, "")
    if from_session and Path(from_session).is_file():
        return from_session
    return shutil.which(CLI_NAME) or next((str(path) for path in _bundled_paths() if path.is_file()), None)


def _bundled_paths() -> list:
    if sys.platform == "darwin":
        return [Path(MACOS_CLI), Path.home() / MACOS_CLI.lstrip("/")]
    if sys.platform.startswith("win"):
        local_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return [Path(WINDOWS_CLI), Path(local_data + WINDOWS_USER_CLI)]
    return [Path(LINUX_CLI)]


# Reading

def hosts() -> Union[list, str]:
    """[{ref, label, is_online, version, problem, registration}] of the registered hosts, or why they cannot be read"""
    answer = _run_json(["host", "ls", "--json"])
    if isinstance(answer, str):
        return answer
    if not isinstance(answer, list):
        return "the host list has an unknown shape"
    return [{"ref": row["serverId"], "label": row.get("label"), "version": row.get("version"),
             "is_online": row.get("status") == STATUS_ONLINE and row.get("enabled") is not False,
             "problem": hide_links(str(row["error"]))[:ERROR_MAX_CHARACTERS] if row.get("error") else None,
             "registration": row.get("registrationId")}
            for row in answer if isinstance(row, dict) and isinstance(row.get("serverId"), str)]


def own_ref() -> Optional[str]:
    answer = _run_json(["daemon", "status", "--json"])
    return answer.get("serverId") if isinstance(answer, dict) else None


def link_ref(link: str) -> Optional[str]:
    """The server id inside a pairing link; None when the text is not one"""
    matched = PAIRING_LINK_PATTERN.fullmatch(link.strip())
    if not matched:
        return None
    payload = matched.group(1).rstrip("=")
    try:
        offer = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode("utf-8"))
    except (ValueError, binascii.Error):
        return None
    server_id = offer.get("serverId") if isinstance(offer, dict) else None
    return server_id if isinstance(server_id, str) and server_id else None


# Changing

def register(link: str, label: str) -> Optional[str]:
    """Register the host of a checked pairing link; None when it went through, else why not (the link hidden)"""
    if link_ref(link) is None:
        return "that text is not a pairing link"
    answer = _run_json(["host", "add", link.strip(), "--label", label, "--json"])
    return answer if isinstance(answer, str) else None


def hide_links(text: str) -> str:
    return re.sub(r"#offer=[^\s\"']+", HIDDEN_LINK, text)


def _run_json(arguments: list) -> Union[dict, list, str]:
    """JSON answer of one CLI call, or the problem as text. Runs from the home folder: the CLI fails to start in a folder it may not read"""
    cli = cli_path()
    if cli is None:
        return "the command line tool was not found"
    try:
        completed = subprocess.run([cli, *arguments], capture_output=True, stdin=subprocess.DEVNULL, cwd=str(Path.home()),
                                   encoding="utf-8", errors="replace", timeout=CLI_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        # The exception text holds the whole command line, so it is never passed on
        return f"no answer within {CLI_TIMEOUT_SECONDS} seconds"
    except OSError as error:
        return error.strerror or type(error).__name__
    if completed.returncode != 0:
        detail = " ".join(hide_links(completed.stderr or completed.stdout or "").split())
        return detail[:ERROR_MAX_CHARACTERS] or f"exit code {completed.returncode}"
    try:
        answer = json.loads(completed.stdout)
    except ValueError:
        return "the answer was not JSON"
    return answer if isinstance(answer, (dict, list)) else "the answer has an unknown shape"
