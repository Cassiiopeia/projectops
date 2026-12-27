"""Slot count a local model server reports (llama-server: GET /props, total_slots)
Asked only at the slots_url the owner wrote into an unlimited profile, which is on this computer
"""
from __future__ import annotations

import http.client
import json
import urllib.parse
from typing import Optional

SLOTS_FIELD = "total_slots"
TIMEOUT_SECONDS = 2
MAX_ANSWER_BYTES = 1024 * 1024


def reported(url: str) -> Optional[int]:
    """The server's slot count; None when it does not answer or names none. No proxy and no redirect is followed"""
    connection = None
    try:
        parts = urllib.parse.urlsplit(url)
        # parts.port raises ValueError for a number no port has
        connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=TIMEOUT_SECONDS)
        connection.request("GET", parts.path or "/")
        response = connection.getresponse()
        answer = json.loads(response.read(MAX_ANSWER_BYTES)) if response.status == 200 else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        if connection:
            connection.close()
    slots = answer.get(SLOTS_FIELD) if isinstance(answer, dict) else None
    return slots if isinstance(slots, int) and not isinstance(slots, bool) and slots > 0 else None
