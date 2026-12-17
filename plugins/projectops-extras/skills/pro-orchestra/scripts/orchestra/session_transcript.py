"""Claude Code transcript of a session: <config folder>/projects/<working folder slug>/<session id>.jsonl, found by the session id
omp and pi keep <agent folder>/sessions/<folder>/<time>_<session id>.jsonl (the running one is in $PI_SESSION_FILE)
Only a file that exists is returned; nothing is read or created
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

PROJECTS_FOLDER_NAME = "projects"
DEFAULT_CONFIG_FOLDER_NAME = ".claude"
# A session id is a UUID: letters, digits, - and _ only (so it can neither leave the folder nor act as a glob pattern)
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,100}")
# Claude Code names a project folder after the working folder with every non-alphanumeric character turned into -
SLUG_UNSAFE_CHARACTERS = re.compile(r"[^A-Za-z0-9]")
CLAUDE_CONFIG_DIR_ENV = "CLAUDE_CONFIG_DIR"
CLAUDE_PROFILE_PREFIX = "claude:"
PI_SESSION_FILE_ENV = "PI_SESSION_FILE"
# agent folder globs under home (.omp, .ompb, ... are separate omp profiles)
PI_HOME_PATTERNS = (".omp*/agent", ".pi/agent")


def find_transcript(session_id, profile: Optional[str] = None, working_folder: Optional[str] = None) -> Optional[str]:
    """Path of the session's transcript, or None when it is not found
    Looked up in the profile's config folder (alias claude:<folder under home>), then $CLAUDE_CONFIG_DIR, then ~/.claude:
    the project folder named after the working folder (default: this process's), else any project folder holding the session id
    """
    if not isinstance(session_id, str) or not SESSION_ID_PATTERN.fullmatch(session_id):
        return None
    file_name = f"{session_id}.jsonl"
    slug = SLUG_UNSAFE_CHARACTERS.sub("-", _working_folder(working_folder))
    try:
        projects_folders = _projects_folders(profile)
    except (RuntimeError, OSError):  # no home folder can be worked out
        return None
    for projects_folder in projects_folders:
        try:
            direct = projects_folder / slug / file_name
            if direct.is_file():
                return str(direct)
            found = next((path for path in sorted(projects_folder.glob(f"*/{file_name}")) if path.is_file()), None)
        except OSError:
            continue
        if found is not None:
            return str(found)
    return _find_pi_transcript(session_id)


def _find_pi_transcript(session_id: str) -> Optional[str]:
    env_file = os.environ.get(PI_SESSION_FILE_ENV)
    if env_file and session_id in Path(env_file).name and Path(env_file).is_file():
        return env_file
    try:
        for pattern in PI_HOME_PATTERNS:
            found = next(iter(sorted(Path.home().glob(f"{pattern}/sessions/*/*_{session_id}.jsonl"))), None)
            if found is not None:
                return str(found)
    except (RuntimeError, OSError):
        return None
    return None


def _working_folder(working_folder: Optional[str]) -> str:
    if working_folder:
        return str(working_folder)
    try:
        return str(Path.cwd())
    except OSError:
        return ""


def _projects_folders(profile: Optional[str]) -> list:
    config_folders = []
    if isinstance(profile, str) and profile.startswith(CLAUDE_PROFILE_PREFIX):
        folder_name = profile[len(CLAUDE_PROFILE_PREFIX):]
        # A plain folder name under home; anything with a separator or dots only is not one
        if folder_name and Path(folder_name).name == folder_name and folder_name not in (".", ".."):
            config_folders.append(Path.home() / folder_name)
    if os.environ.get(CLAUDE_CONFIG_DIR_ENV):
        config_folders.append(Path(os.environ[CLAUDE_CONFIG_DIR_ENV]).expanduser())
    config_folders.append(Path.home() / DEFAULT_CONFIG_FOLDER_NAME)
    unique_folders = list(dict.fromkeys(config_folders))
    return [folder / PROJECTS_FOLDER_NAME for folder in unique_folders]
