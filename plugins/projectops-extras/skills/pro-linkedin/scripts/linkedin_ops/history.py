"""Pacing ledger, run log and what last worked on this computer. No post or comment text is written here."""
from __future__ import annotations

import json
import time

from linkedin_ops import projectops_paths, store

DAY_SECONDS = 86400


def _ledger_path():
    return store.work_folder() / "submits.json"


def submit_times(now: float | None = None) -> list[float]:
    """Final-button presses of the last 24 hours"""
    now = time.time() if now is None else now
    return [stamp for stamp in store.read_json(_ledger_path(), []) if now - stamp < DAY_SECONDS]


def pacing_refusal(settings: dict, is_local_site: bool, now: float | None = None) -> dict | None:
    """None when the final button may be pressed now"""
    now = time.time() if now is None else now
    if is_local_site:
        return None
    recent = submit_times(now)
    if len(recent) >= settings["daily_limit"]:
        return {"ok": False, "code": "daily_limit_reached", "count_24h": len(recent),
                "error": f"{len(recent)} actions in the last 24 hours (limit {settings['daily_limit']})",
                "next": "stop for today; tell the user"}
    wait = int(settings["min_gap_seconds"] - (now - max(recent))) if recent else 0
    if wait > 0:
        return {"ok": False, "code": "too_soon", "wait_seconds": wait,
                "error": f"the previous action was less than {settings['min_gap_seconds']} seconds ago",
                "next": f"submit again after {wait} seconds"}
    return None


def record_submit(now: float | None = None) -> None:
    """Called before the click, so a crash during it still counts"""
    now = time.time() if now is None else now
    store.write_json(_ledger_path(), [*submit_times(now), now])


def log_run(entry: dict) -> None:
    folder = projectops_paths.prepare_log_dir(store.SKILL_FOLDER)
    line = json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), **entry}, ensure_ascii=False)
    with open(folder / f"runs-{time.strftime('%Y-%m')}.jsonl", "a", encoding="utf-8") as stream:
        stream.write(line + "\n")


def recent_runs(limit: int = 20) -> list[dict]:
    folder = projectops_paths.log_dir(store.SKILL_FOLDER)
    lines = []
    for path in sorted(folder.glob("runs-*.jsonl")):
        lines.extend(path.read_text(encoding="utf-8").splitlines())
    return [json.loads(line) for line in lines[-limit:] if line.strip()]


def _worked_path():
    return store.work_folder() / "worked.json"


def worked() -> dict:
    return store.read_json(_worked_path(), {})


def record_worked(action: str, stage: str, page_path: str, matched: dict) -> None:
    """Which address and labels matched, per action — the next session trusts these first"""
    data = worked()
    entry = data.get(action, {})
    entry.update({f"last_{stage}": time.strftime("%Y-%m-%d"), "page_path": page_path})
    entry.setdefault("matched", {}).update(matched)
    data[action] = entry
    store.write_json(_worked_path(), data)


def notes_path():
    return store.work_folder() / "notes.md"


def add_note(text: str) -> None:
    with open(notes_path(), "a", encoding="utf-8") as stream:
        stream.write(f"- {time.strftime('%Y-%m-%d')} {text.strip()}\n")


def notes() -> list[str]:
    try:
        return notes_path().read_text(encoding="utf-8").splitlines()[-20:]
    except FileNotFoundError:
        return []
