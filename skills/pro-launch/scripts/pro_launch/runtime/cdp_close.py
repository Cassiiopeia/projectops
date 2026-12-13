"""Ask a browser to close itself over CDP, using only the standard library.

A headless browser on Windows has no window, so `taskkill` without `/F` cannot reach it (#1422). `Browser.close` is the
clean way out: cookies are written before it exits. A Playwright call waits without limit on a hung browser (#712), so
this speaks the few bytes of HTTP and websocket itself, with a timeout on every step.
"""
from __future__ import annotations

import base64
import json
import os
import socket
import urllib.parse
import urllib.request

CLOSE_REQUEST_TIMEOUT_SECONDS = 3.0
_CLOSE_COMMAND = json.dumps({"id": 1, "method": "Browser.close"}).encode()


def _masked_text_frame(payload: bytes) -> bytes:
    """One final text frame from a client (RFC 6455: client frames must be masked). Payload under 126 bytes."""
    mask = os.urandom(4)
    return bytes([0x81, 0x80 | len(payload)]) + mask + bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))


def request_browser_close(cdp: str, timeout: float = CLOSE_REQUEST_TIMEOUT_SECONDS) -> bool:
    """True if the browser took the request. False on any failure — the caller then kills the process."""
    try:
        with urllib.request.urlopen(f"{cdp.rstrip('/')}/json/version", timeout=timeout) as response:
            target = urllib.parse.urlsplit(json.loads(response.read())["webSocketDebuggerUrl"])
        with socket.create_connection((target.hostname, target.port), timeout=timeout) as connection:
            key = base64.b64encode(os.urandom(16)).decode()
            connection.sendall((f"GET {target.path} HTTP/1.1\r\nHost: {target.netloc}\r\nUpgrade: websocket\r\n"
                                f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                                "Sec-WebSocket-Version: 13\r\n\r\n").encode())
            if b" 101 " not in connection.recv(4096).split(b"\r\n", 1)[0]:
                return False
            connection.sendall(_masked_text_frame(_CLOSE_COMMAND))
            connection.recv(4096)   # the reply, or the connection closing: either way the request arrived
        return True
    except Exception:
        return False
