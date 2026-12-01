"""Host scheduler jobs that mention gbrain (read only): launchd plists, crontab lines, Windows tasks
One reader for doctor's existing_runners (kind, name) and transcript coverage (full text)
"""
from __future__ import annotations

import os
import shutil
import subprocess

from . import common

SCHEDULER_TIMEOUT_SECONDS = 20
# crontab lines have no job name: the line itself, cut to this length, stands in for it
CRONTAB_NAME_CHARACTERS = 120


def read_gbrain_runners() -> list[dict]:
    """Scheduler jobs mentioning gbrain > [{kind, name, text}] (text: whole plist or crontab line, '' when unreadable)"""
    runners = []
    agents = common.home() / "Library" / "LaunchAgents"
    if agents.is_dir():
        for path in sorted(agents.glob("*.plist")):
            text = path.read_text(encoding="utf-8", errors="replace")
            if "gbrain" in text.lower():
                runners.append({"kind": "launchd", "name": path.stem, "text": text})
    is_windows = os.name == "nt"
    if is_windows:
        command = ["schtasks", "/Query", "/FO", "CSV", "/NH"]
    elif shutil.which("crontab"):
        command = ["crontab", "-l"]
    else:
        return runners
    try:
        completed = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                                   timeout=SCHEDULER_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        return runners + [{"kind": command[0], "name": "unknown", "text": ""}]
    for line in (completed.stdout or "").splitlines():
        if "gbrain" in line.lower() and not line.lstrip().startswith("#"):
            # schtasks CSV: first column is the task name
            name = line.split('","')[0].strip('"') if is_windows else line.strip()[:CRONTAB_NAME_CHARACTERS]
            runners.append({"kind": "schtasks" if is_windows else "crontab", "name": name, "text": line})
    return runners
