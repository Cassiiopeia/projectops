"""The user's own comment rules: orchestra style rules with a comment- id (one store, written by `orchestra style add`)

Layers: config.json orchestra.style (every repo) < orchestra.projects.<project key>.style (one repo). Read only.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

from .projectops_paths import config_file

COMMENT_RULE_PREFIX = "comment-"
# Same override pro-orchestra reads (path to a trial config.json)
ORCHESTRA_CONFIG_ENV = "PRO_ORCHESTRA_CONFIG"
SECTION_KEY = "orchestra"
PROJECTS_KEY = "projects"
STYLE_KEY = "style"
RULE_FIELDS = ("id", "text", "text_user", "good", "bad")
# Project key as pro-orchestra builds it: owner-repo from origin, else the folder name
REMOTE_OWNER_REPO_PATTERN = re.compile(r"[:/]([^:/\s]+)/([^/\s]+?)(?:\.git)?/?$")
UNSAFE_KEY_CHARACTERS = re.compile(r'[\\/:*?"<>|\s\x00-\x1f]+')
STYLE_ORDER = ["personal_comment_rules", "surrounding_file", "comment_style", "conventions 7.7"]
SAVE_COMMAND = ('orchestra style add --id comment-<name> --text "<rule in English>" --text-user "<the user\'s words>" '
                '[--good "<comment>"] [--bad "<comment>"] [--projects <owner/repo>]')


def comment_rules(root: Path) -> dict:
    """{project, rules: [{id, text, ..., source: user | personal}], config_unreadable}"""
    project = project_key(root)
    try:
        whole = json.loads(_config_path().read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {"project": project, "rules": [], "config_unreadable": False}
    except (OSError, UnicodeDecodeError, ValueError):
        return {"project": project, "rules": [], "config_unreadable": True}
    section = _mapping(_mapping(whole).get(SECTION_KEY))
    personal = _mapping(_mapping(section.get(PROJECTS_KEY)).get(project))
    rules: dict = {}
    for source, layer in (("user", section), ("personal", personal)):
        for rule in _comment_entries(_mapping(layer.get(STYLE_KEY)).get("rules"), project):
            rules[rule["id"]] = {**rule, "source": source}
    return {"project": project, "rules": list(rules.values()), "config_unreadable": False}


def project_key(root: Path) -> str:
    try:
        url = subprocess.run(["git", "-C", str(root), "config", "--get", "remote.origin.url"], capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        url = ""
    matched = REMOTE_OWNER_REPO_PATTERN.search(url)
    text = f"{matched.group(1)}-{matched.group(2)}" if matched else root.name
    return UNSAFE_KEY_CHARACTERS.sub("-", text).strip(".-") or "project"


def _config_path() -> Path:
    override = os.environ.get(ORCHESTRA_CONFIG_ENV)
    return Path(override).expanduser() if override else config_file()


def _comment_entries(value, project: str) -> list:
    """Comment rules from a list (config.json) or a mapping keyed by id, that fit this project"""
    if isinstance(value, dict):
        value = [{**entry, "id": name} for name, entry in value.items() if isinstance(entry, dict)]
    entries = []
    for entry in value if isinstance(value, list) else []:
        if not isinstance(entry, dict) or not str(entry.get("id", "")).startswith(COMMENT_RULE_PREFIX):
            continue
        if not isinstance(entry.get("text"), str) or not entry["text"].strip():
            continue
        projects = _mapping(entry.get("applies_to")).get("projects")
        if projects and project.lower() not in [str(item).replace("/", "-").lower() for item in projects]:
            continue
        entries.append({name: entry[name] for name in RULE_FIELDS if isinstance(entry.get(name), str)})
    return entries


def _mapping(value) -> dict:
    return value if isinstance(value, dict) else {}
