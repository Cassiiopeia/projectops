"""Which sites will ask for sign-in again after the browser closes. Reads host names only, never names or values."""
from __future__ import annotations

import sqlite3
from pathlib import Path

# Chromium moved the cookie database under Network/; older profiles keep it next to it
_COOKIE_DATABASES = ("Default/Network/Cookies", "Default/Cookies")
# Server-only session cookies: the kind a sign-in uses. Script-readable ones are mostly page state
_QUERY = "SELECT DISTINCT host_key FROM cookies WHERE is_persistent = 0 AND is_httponly = 1 ORDER BY host_key"


def session_cookie_hosts(profile_directory: str | None) -> list[str]:
    """Hosts holding cookies the next launch drops. Empty when there is no database or it cannot be read."""
    if not profile_directory:
        return []
    for relative_path in _COOKIE_DATABASES:
        database = Path(profile_directory) / relative_path
        if not database.is_file():
            continue
        try:
            connection = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True, timeout=1)
            try:
                return [host for (host,) in connection.execute(_QUERY)]
            finally:
                connection.close()
        except sqlite3.Error:
            return []
    return []
