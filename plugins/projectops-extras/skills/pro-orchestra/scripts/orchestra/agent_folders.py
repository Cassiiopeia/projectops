"""omp and pi agent folders on this computer, and the custom models their models.yml or models.json declare
Only provider names and model ids are read, never a key, address or header. setup reports them and suggests unlimited profiles
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Optional

from .unlimited import DEFAULT_TIERS

# (agent id, folder glob under home): .omp, .ompb, ... are separate omp profiles
AGENT_FOLDER_GLOBS = (("omp", ".omp*/agent"), ("pi", ".pi/agent"))
# Both agents read this variable for the folder of the running profile
AGENT_DIR_ENV = "PI_CODING_AGENT_DIR"
MODELS_FILE_NAMES = ("models.yml", "models.yaml", "models.json")
# A models file larger than this is not read
MAX_MODELS_FILE_BYTES = 1024 * 1024
PROVIDERS_KEY = "providers"
MODELS_KEY = "models"
# One model id line in YAML: "- id: x", "id: x" or "- {id: x, ...}"
YAML_ID_PATTERN = re.compile(r"""^(?:-\s+)?\{?\s*id\s*:\s*(?P<id>"[^"]+"|'[^']+'|[^,}\s#]+)""")
ALIAS_UNSAFE_CHARACTERS = re.compile(r"[^A-Za-z0-9_.-]+")


def detect() -> list:
    """[{agent, folder, models: [provider/id, ...]}] for every omp or pi agent folder found, in a stable order"""
    folders: list = []
    try:
        home = Path.home()
        for agent, pattern in AGENT_FOLDER_GLOBS:
            folders += [(agent, folder) for folder in sorted(home.glob(pattern)) if folder.is_dir()]
    except (RuntimeError, OSError):
        return []
    env_folder = os.environ.get(AGENT_DIR_ENV)
    if env_folder and Path(env_folder).is_dir() and all(Path(env_folder).resolve() != folder.resolve() for _, folder in folders):
        folders.append(("omp" if "omp" in Path(env_folder).parent.name else "pi", Path(env_folder)))
    return [{"agent": agent, "folder": str(folder), "models": models_in(folder)} for agent, folder in folders]


def models_in(folder: Path) -> list:
    """provider/id of every custom model in the folder's models file (the first one found); [] when none can be read"""
    for name in MODELS_FILE_NAMES:
        path = folder / name
        try:
            if not path.is_file() or path.stat().st_size > MAX_MODELS_FILE_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        return _json_models(text) if path.suffix == ".json" else _yaml_models(text)
    return []


def suggested_profiles(found: list) -> list:
    """One unlimited_profiles entry per distinct agent and model, for the owner to confirm (a custom model may still be paid)"""
    entries: list = []
    seen: set = set()
    for row in found:
        for model in row["models"]:
            if (row["agent"], model) in seen:
                continue
            seen.add((row["agent"], model))
            entries.append({"alias": alias_for(row["agent"], model, {entry["alias"] for entry in entries}),
                            "agent": row["agent"], "model": model, "tiers": list(DEFAULT_TIERS)})
    return entries


def alias_for(agent: str, model: str, taken: Optional[set] = None) -> str:
    """<agent>-<model id> (provider added when that is taken): letters, digits, . _ - only"""
    provider, _, model_id = model.rpartition("/")
    alias = ALIAS_UNSAFE_CHARACTERS.sub("-", f"{agent}-{model_id}").strip("-")
    if taken and alias in taken:
        alias = ALIAS_UNSAFE_CHARACTERS.sub("-", f"{agent}-{provider}-{model_id}").strip("-")
    return alias


def _json_models(text: str) -> list:
    try:
        whole = json.loads(text)
    except ValueError:
        return []
    providers = whole.get(PROVIDERS_KEY) if isinstance(whole, dict) else None
    found = []
    for provider, settings in (providers.items() if isinstance(providers, dict) else []):
        models = settings.get(MODELS_KEY) if isinstance(settings, dict) else None
        for model in models if isinstance(models, list) else []:
            if isinstance(model, dict) and isinstance(model.get("id"), str) and model["id"]:
                found.append(f"{provider}/{model['id']}")
    return found


def _yaml_models(text: str) -> list:
    """providers: > <provider>: > models: > - id: <id>, read by indentation (the file may use more YAML than this reads)"""
    found: list = []
    providers_indent = provider_indent = models_indent = None
    provider = None
    for raw in text.splitlines():
        body = raw.strip()
        if not body or body.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if providers_indent is not None and indent <= providers_indent:
            providers_indent = provider_indent = models_indent = provider = None
        if providers_indent is None:
            if body == f"{PROVIDERS_KEY}:":
                providers_indent = indent
            continue
        if provider_indent is None or indent <= provider_indent:
            provider_indent, models_indent = indent, None
            provider = _unquoted(body[:-1]) if body.endswith(":") else None
            continue
        # A block list may sit at the indent of its key
        if models_indent is not None and (indent < models_indent or (indent == models_indent and not body.startswith("-"))):
            models_indent = None
        if models_indent is None:
            if body == f"{MODELS_KEY}:":
                models_indent = indent
            continue
        matched = YAML_ID_PATTERN.match(body)
        if provider and matched:
            found.append(f"{provider}/{_unquoted(matched.group('id'))}")
    return found


def _unquoted(text: str) -> str:
    text = text.strip()
    return text[1:-1] if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"" else text
