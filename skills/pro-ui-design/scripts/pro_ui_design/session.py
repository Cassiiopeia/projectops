"""Mockup session: folder location, session.json read/write, per-repo current session pointer
Session folder layout: {run_dir}/session.json, screens/ (mockups, assets), state/ (events.jsonl, server-info.json, server.log)
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from common.paths import resolve_output_path
from common.projectops_paths import work_dir
from common.title import normalize

from pro_ui_design.settings import SKILL_ID

SESSION_FILE_NAME = "session.json"
SCREENS_FOLDER_NAME = "screens"
STATE_FOLDER_NAME = "state"
EVENTS_FILE_NAME = "events.jsonl"
SERVER_INFO_FILE_NAME = "server-info.json"
SERVER_LOG_FILE_NAME = "server.log"
SESSION_KEY_BYTES = 32


@dataclass
class Session:
    run_dir: str
    title: str
    key: str
    issue: int | None = None
    port: int = 0
    server_token: str = ""
    idle_seconds: int = 14400
    viewer: dict = field(default_factory=dict)

    @property
    def screens_dir(self) -> Path:
        return Path(self.run_dir) / SCREENS_FOLDER_NAME

    @property
    def state_dir(self) -> Path:
        return Path(self.run_dir) / STATE_FOLDER_NAME

    @property
    def url(self) -> str:
        return f"http://localhost:{self.port}/?key={self.key}"


def _git_top_level(root: Path) -> str | None:
    try:
        output = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return output.stdout.strip() if output.returncode == 0 and output.stdout.strip() else None


def _project_hash(root: Path) -> str:
    """Repo or folder path > short hash (keeps repos without a remote apart)"""
    identity = _git_top_level(root) or str(root.resolve())
    return hashlib.sha256(str(Path(identity).resolve()).encode("utf-8")).hexdigest()[:16]


def _pointer_file(root: Path) -> Path:
    return work_dir(SKILL_ID) / "current" / f"{_project_hash(root)}.json"


def resolve_run_dir(root: Path, title: str, issue: int | None) -> tuple[Path | None, dict]:
    """Session folder: Git repo > output folder (auto .gitignore), otherwise > projectops state folder"""
    if _git_top_level(root) is None:
        name = f"{date.today():%Y%m%d}_{normalize(title) or 'untitled'}"
        return work_dir(SKILL_ID) / "sessions" / _project_hash(root) / name, {"gitignore": "outside_repo"}
    resolved = resolve_output_path(SKILL_ID, title, root=str(root), issue=issue)
    if resolved.get("ok") is False:
        return None, resolved
    document = Path(resolved["path"])
    return document.parent / document.stem, {"gitignore": resolved.get("gitignore"),
                                             "output_root": resolved.get("output_root")}


def write_json_atomically(path: Path, payload: dict) -> None:
    """Temp file > replace: no half-written JSON even when server and CLI read at once"""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(descriptor, "w", encoding="utf-8") as temporary_file:
        json.dump(payload, temporary_file, ensure_ascii=False, indent=2)
    os.replace(temporary_name, path)


def load_session(run_dir: Path) -> Session | None:
    try:
        data = json.loads((run_dir / SESSION_FILE_NAME).read_text(encoding="utf-8"))
        return Session(run_dir=str(run_dir), title=data["title"], key=data["key"], issue=data.get("issue"),
                       port=int(data.get("port") or 0), server_token=data.get("server_token") or "",
                       idle_seconds=int(data.get("idle_seconds") or 14400), viewer=data.get("viewer") or {})
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_session(session: Session) -> None:
    write_json_atomically(Path(session.run_dir) / SESSION_FILE_NAME, asdict(session))


def create_or_reuse_session(root: Path, run_dir: Path, title: str, issue: int | None) -> Session:
    """Same session folder keeps key and port (open tab URLs stay valid)"""
    session = load_session(run_dir)
    if session is None:
        session = Session(run_dir=str(run_dir), title=title, key=secrets.token_hex(SESSION_KEY_BYTES), issue=issue)
    session.screens_dir.mkdir(parents=True, exist_ok=True)
    session.state_dir.mkdir(parents=True, exist_ok=True)
    set_current_session(root, session)
    return session


def _read_pointer(root: Path) -> dict:
    try:
        pointer = json.loads(_pointer_file(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return pointer if isinstance(pointer, dict) else {}


def set_current_session(root: Path, session: Session) -> None:
    """Pointer: current session + session folder per title (find by title, resume another day)"""
    pointer = _read_pointer(root)
    sessions = pointer.get("sessions") if isinstance(pointer.get("sessions"), dict) else {}
    sessions[session.title] = session.run_dir
    write_json_atomically(_pointer_file(root), {"run_dir": session.run_dir, "sessions": sessions})


def find_session_by_title(root: Path, title: str) -> Session | None:
    run_dir = (_read_pointer(root).get("sessions") or {}).get(title)
    return load_session(Path(run_dir)) if run_dir else None


def find_session(root: Path, title: str | None = None) -> Session | None:
    """The titled session if given, else the last session started in this project"""
    return find_session_by_title(root, title) if title else find_current_session(root)


def list_project_sessions(root: Path) -> list[Session]:
    run_dirs = (_read_pointer(root).get("sessions") or {}).values()
    return [session for session in (load_session(Path(run_dir)) for run_dir in run_dirs) if session is not None]


def find_current_session(root: Path) -> Session | None:
    """Recover even after conversation compaction: repo > last session"""
    run_dir = _read_pointer(root).get("run_dir")
    return load_session(Path(run_dir)) if run_dir else None
