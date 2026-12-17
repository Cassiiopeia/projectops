"""Browser caches of the launch folder: the rules live in pro-launch, so this only calls `launch clean`."""
from __future__ import annotations

import json
import subprocess
import sys

from .projectops_paths import bin_dir

ENTRY_FILE_NAME = "projectops_cli.py"
TIMEOUT_SECONDS = 600


def run(is_confirmed: bool, list_path: str | None) -> dict:
    """Dry run without --yes; with it, `launch clean` removes what the accepted list holds"""
    entry = bin_dir() / ENTRY_FILE_NAME
    if not entry.is_file():
        return {"ok": False, "code": "launch_unavailable", "summary": "the projectops core plugin is not set up here",
                "next": "install or update the projectops plugin, then run `browser` again"}
    command = [sys.executable, str(entry), "launch", "clean"]
    if is_confirmed:
        command += ["--apply", "--yes"] + (["--list", list_path] if list_path else [])
    try:
        finished = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=TIMEOUT_SECONDS)
        answer = json.loads(finished.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return {"ok": False, "code": "launch_clean_failed", "summary": str(error)[:300],
                "next": "run `launch clean` of pro-launch directly and read its answer"}
    if answer.get("code") == "dry_run":
        answer["next"] = f"show the list to the user; only after they read it and said yes: browser --yes --list {answer['full_list']}"
    return {**answer, "location": "projectops-browser"}
