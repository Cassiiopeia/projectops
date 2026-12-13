"""Pluggable sources of things worth posting. Each returns short topics: titles and counts, never raw chats"""
from __future__ import annotations

import datetime as dt
import glob
import json
import os
import re
import urllib.request
from pathlib import Path

from linkedin_ops import projectops_paths, store

SENSITIVE = [r"[\w.+-]+@[\w-]+\.\w+", r"\b\d{1,3}(\.\d{1,3}){3}\b", r"\b(gh[pousr]_|sk-|AKIA)\w+",
             r"\b(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{24,}\b", r"\.(internal|local|corp|lan)\b",
             r"(?i)password|secret|token|credential|비밀번호|카톡|kakaotalk|계좌|주민"]


def is_safe(title: str, blocked: list[str]) -> bool:
    if any(re.search(pattern, title) for pattern in SENSITIVE):
        return False
    return not any(word.lower() in title.lower() for word in blocked)


def topic(source: str, title: str, date: str, **detail) -> dict:
    return {"source": source, "title": " ".join(title.split())[:140], "date": date[:10], "detail": detail}


def _since(days: int) -> float:
    return dt.datetime.now().timestamp() - days * 86400


def _day(stamp: float) -> str:
    return dt.date.fromtimestamp(stamp).isoformat()


def _github(path: str, token: str):
    request = urllib.request.Request("https://api.github.com" + path, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "projectops-linkedin",
        **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def github(days: int, options: dict) -> list[dict]:
    """Repositories of the user and their organizations: what each is, how alive, where to see it"""
    config = store.read_json(projectops_paths.config_file(), {}).get("github", {})
    token = config.get("global_pat") or config.get("pat") or ""
    if not token and not options.get("github_user"):
        raise store.SettingError("no GitHub token or github_user setting")
    base = "/user/repos?affiliation=owner,organization_member&" if token else f"/users/{options['github_user']}/repos?"
    repos = []
    for page in range(1, 6):
        batch = _github(f"{base}per_page=100&sort=pushed&page={page}", token)
        repos += batch
        if len(batch) < 100:
            break
    repos = [r for r in repos if not r["fork"] and (options.get("include_private") or not r["private"])]
    found = []
    for rank, repo in enumerate(repos):
        release = None
        if rank < 25:
            releases = _github(f"/repos/{repo['full_name']}/releases?per_page=1", token)
            release = releases[0]["tag_name"] if releases else None
        found.append(topic("github", f"{repo['name']}: {repo['description'] or ''}", repo["pushed_at"],
                           url=repo["html_url"], site=repo["homepage"] or None, stars=repo["stargazers_count"],
                           release=release, language=repo["language"], is_private=repo["private"],
                           is_archived=repo["archived"]))
    return found


def _jsonl(path: str):
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def sessions(days: int, options: dict) -> list[dict]:
    """Session titles of Claude Code, Codex and Paseo on this computer. Message text is never read out"""
    home, since, found = str(Path.home()), _since(days), {}
    for path in glob.glob(home + "/.claude*/projects/*/*.jsonl"):
        if os.path.getmtime(path) < since:
            continue
        title, folder = "", ""
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if '"aiTitle"' in line:
                    title = json.loads(line).get("aiTitle", title)
                elif not folder and '"cwd"' in line:
                    folder = Path(json.loads(line).get("cwd") or "").name
        if title:
            found[title] = topic("session", title, _day(os.path.getmtime(path)), project=folder)
    for row in _jsonl(home + "/.codex/session_index.jsonl") if os.path.exists(home + "/.codex/session_index.jsonl") else []:
        if row.get("thread_name") and str(row.get("updated_at", ""))[:10] >= _day(since):
            found[row["thread_name"]] = topic("session", row["thread_name"], row["updated_at"], project="")
    for path in glob.glob(home + "/.paseo/agents/**/*.json", recursive=True):
        data = store.read_json(Path(path), {}) if os.path.getmtime(path) >= since else {}
        if data.get("title"):
            found[data["title"]] = topic("session", data["title"], _day(os.path.getmtime(path)),
                                         project=Path(data.get("cwd") or "").name)
    return list(found.values())


def notes(days: int, options: dict) -> list[dict]:
    """Headings of knowledge notes in the folders the user named"""
    found = []
    for folder in options.get("note_folders", []):
        for path in Path(folder).rglob("*.md"):
            if path.stat().st_mtime < _since(days):
                continue
            head = next((line for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
                         if line.startswith("# ")), "# " + path.stem)
            found.append(topic("notes", head[2:], _day(path.stat().st_mtime), project=Path(folder).parent.name))
    return found


# A new source is one function here; nothing else changes
SOURCES = {"github": github, "sessions": sessions, "notes": notes}


def collect(names: list[str], days: int, options: dict) -> tuple[list[dict], dict]:
    found, errors, dropped = [], {}, 0
    for name in names:
        try:
            items = SOURCES[name](days, options)
        except Exception as error:  # one broken source must not hide the others
            errors[name] = f"{type(error).__name__}: {str(error)[:100]}"
            continue
        safe = [item for item in items if is_safe(item["title"] + " " + str(item["detail"].get("project", "")),
                                                  options.get("blocked_words", []))]
        dropped += len(items) - len(safe)
        found += safe
    return found, {"errors": errors, "dropped_as_sensitive": dropped}
