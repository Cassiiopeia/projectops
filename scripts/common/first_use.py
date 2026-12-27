"""First use of a skill: whether to offer a recommended setup, and remembering that it was offered
State: config.json "first_use".<skill id> = offered | accepted | declined, per computer
The skill detects and words its own card. Standard library only: extras packages hold a generated copy
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Callable, Optional

SECTION_KEY = "first_use"
# "off": a program reads the answer, so a card would never reach a person
OFF_ENV = "PROJECTOPS_FIRST_USE"
OFF_VALUE = "off"
OFFERED = "offered"
ACCEPTED = "accepted"
DECLINED = "declined"
CARD_LANGUAGES = ("en", "ko")
PRIVATE_FILE_MODE = 0o600
# Read by the agent, so English; the card itself is in the user's language
CARD_STEPS = ("first_use holds a one-time setup offer. Do the request first if it can be done without it. Then show "
              "first_use.<ko or en>.card in the user's language, as written. Yes, \"I don't know\" or \"you choose\": run its "
              "yes command. No: run first_use.no. A change: follow its change line. No reply or another subject: run "
              "nothing. A worker or sub-agent shows nothing and runs nothing")


def read(path: Path) -> Optional[dict]:
    """The whole config.json; {} when there is none, None when it cannot be read (then it is never rewritten)"""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write(path: Path, data: dict) -> None:
    """Replace the file in one step, keeping its mode (it can hold tokens); a new file is private"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    # Created private: the content can hold tokens before the mode below is set
    temporary.touch(mode=PRIVATE_FILE_MODE)
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(temporary, (path.stat().st_mode & 0o777) if path.exists() else PRIVATE_FILE_MODE)
    os.replace(temporary, path)


def state_of(data: dict, skill_id: str) -> Optional[str]:
    section = data.get(SECTION_KEY)
    return section.get(skill_id) if isinstance(section, dict) else None


def record(path: Path, skill_id: str, state: str) -> bool:
    """Save the state and keep everything else; False when the file cannot be read or written"""
    data = read(path)
    if data is None:
        return False
    section = data.get(SECTION_KEY)
    data[SECTION_KEY] = {**(section if isinstance(section, dict) else {}), skill_id: state}
    try:
        write(path, data)
    except OSError:
        return False
    return True


def offer(path: Path, skill_id: str, has_own_settings: Callable[[dict], bool],
          build_versions: Callable[[], Optional[dict]], no_command: str) -> Optional[dict]:
    """The first_use field for an answer, or None
    None when: offers are off, the file is unreadable, the skill was offered before or already has settings of the
    user's own, there is nothing to recommend (build_versions gives None), or the offer cannot be remembered
    build_versions: {language: {card, yes, change}}. The offer counts from the moment it is returned
    """
    if os.environ.get(OFF_ENV) == OFF_VALUE:
        return None
    data = read(path)
    if data is None or state_of(data, skill_id) or has_own_settings(data):
        return None
    versions = build_versions()
    if not versions or not record(path, skill_id, OFFERED):
        return None
    return {**versions, "no": no_command}


def command(script: Path, *arguments: str) -> str:
    """A command line that runs this script again, for the agent to run as written"""
    python = "python" if sys.platform == "win32" else "python3"
    return " ".join([python, f'"{script.as_posix()}"', *arguments])


def next_step(original: Optional[str]) -> str:
    return f"{original}. {CARD_STEPS}" if original else CARD_STEPS
