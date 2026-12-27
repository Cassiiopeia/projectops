"""First use of the GitHub skills: recommend the repository entry and language, save them after one yes
The token is never detected into the card or written here: the user types it into the credential store themselves
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from common import config, first_use
from common.preferences import _find_repo, detect_repo
from common.projectops_paths import bin_dir

SKILL_ID = "pro-github"
# Credential store entry the recommended setup points at
CREDENTIAL_NAME = "github"
TOKEN_PAGE = "https://github.com/settings/tokens"
SCRIPT = Path(__file__).resolve().parents[1] / "github_cli.py"
I18N_FOLDER = Path(__file__).resolve().parent / "i18n"


def text(language: str, key: str, **params) -> str:
    table = json.loads((I18N_FOLDER / f"{language}.json").read_text(encoding="utf-8"))
    return table[key].format(**params)


def language_of(requested: str | None) -> str:
    """--lang > preferences.language > LC_ALL / LANG > en"""
    data = config.load()
    preferences = data.get("preferences") if isinstance(data, dict) else None
    saved = preferences.get("language") if isinstance(preferences, dict) else None
    chosen = requested or saved or os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
    return "ko" if str(chosen).lower().startswith("ko") else "en"


def has_own_settings(data: dict) -> bool:
    return bool(data.get("github")) or bool(config.get_github_pat())


def versions() -> dict:
    """{language: {card, yes, change}} for the repository of the current folder"""
    owner, repo = detect_repo()
    found = {}
    for language in first_use.CARD_LANGUAGES:
        looked = text(language, "looked_repo", repository=f"{owner}/{repo}") if owner else text(language, "looked_none")
        found[language] = {"card": text(language, "card", looked=looked),
                           "yes": first_use.command(SCRIPT, "setup", "--yes", "--lang", language),
                           "change": text(language, "change")}
    return found


def attach(payload: dict) -> None:
    """Add the offer to a missing_pat answer of a person who has no GitHub settings at all"""
    path = config.config_path()
    field = first_use.offer(path, SKILL_ID, has_own_settings, versions,
                            first_use.command(SCRIPT, "setup", "--decline"))
    if field:
        payload["first_use"] = field
        payload["next"] = first_use.next_step(payload.get("next"))


def token_command() -> str:
    """The command the user runs in their own terminal: hidden input, nothing through the chat"""
    return first_use.command(bin_dir() / "projectops_cli.py", "launch", "cred", "set", "--name", CREDENTIAL_NAME,
                             "--secret-field", "token", "--prompt")


def apply(language: str) -> dict:
    """Write only what is not there yet. Returns the saved and kept setting names; ValueError without writing"""
    # Asked first: nothing slow may sit between reading the file and writing it back
    owner, repo = detect_repo()
    path = config.config_path()
    data = first_use.read(path)
    if data is None:
        raise ValueError("config.json could not be read; nothing was changed")
    saved, kept = [], []
    github = data.setdefault("github", {})
    if not isinstance(github, dict):
        raise ValueError("the github setting is not an object; nothing was changed")

    if github.get("global_pat") or github.get("global_pat_cred"):
        kept.append("token")
    else:
        github["global_pat_cred"] = CREDENTIAL_NAME
        saved.append("token name")

    if owner:
        repos = github.setdefault("repos", [])
        if not isinstance(repos, list):
            raise ValueError("github.repos is not a list; nothing was changed")
        if _find_repo(data, owner, repo):
            kept.append("repository")
        else:
            is_first = not any(isinstance(entry, dict) and entry.get("default") for entry in repos)
            repos.append({"name": repo, "owner": owner, "repo": repo, "default": is_first})
            saved.append("repository")

    preferences = data.setdefault("preferences", {})
    if isinstance(preferences, dict) and not preferences.get("language"):
        preferences["language"] = language
        saved.append("language")
    else:
        kept.append("language")

    first_use.write(path, data)
    first_use.record(path, SKILL_ID, first_use.ACCEPTED)
    return {"saved": saved, "kept": kept}
