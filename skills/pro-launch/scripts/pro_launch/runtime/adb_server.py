"""Why the adb server does not answer: who holds its port. Read only, nothing is stopped or changed."""
from __future__ import annotations

import os

from common.proc import run

from pro_launch.runtime import procs

DEFAULT_PORT = 5037
# The first line of every answered `adb devices`; without it the empty list means "not asked", not "no device"
_ANSWER_HEADER = "List of devices attached"


def server_port() -> int:
    value = os.environ.get("ANDROID_ADB_SERVER_PORT", "")
    return int(value) if value.isdigit() else DEFAULT_PORT


def read_devices(adb: str) -> tuple[list[str], dict | None]:
    """(serials in the device state, failure fields when the server does not answer)"""
    text = run([adb, "devices"])
    if _ANSWER_HEADER not in text:
        return [], _server_failure(server_port())
    rows = [line.split() for line in text.splitlines()]
    return [row[0] for row in rows if len(row) >= 2 and row[1] == "device"], None


def _server_failure(port: int) -> dict:
    holders = procs.port_holders(port)
    names = ", ".join(f"{holder['name'] or 'unknown program'} (PID {holder['pid']})" for holder in holders)
    if not holders:
        cause = f"no program was found on port {port}"
        next_step = "Run `adb start-server` and read its message (Windows log: %TEMP%/adb.log)"
    elif all((holder["name"] or "").lower().startswith("adb") for holder in holders):
        cause = f"port {port} is held by {names}, which does not answer"
        next_step = "Ask the user before ending it with `adb kill-server`: other sessions share the adb server"
    else:
        cause = f"port {port} is used by {names}"
        next_step = ("Ask the user to close that program or move its port, or set ANDROID_ADB_SERVER_PORT "
                     "to a free port for the adb commands. Nothing was stopped or changed")
    return {"code": "adb_server_unavailable", "port": port, "port_holders": holders,
            "error": f"The adb server does not answer: {cause}", "next": next_step}
