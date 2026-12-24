"""Orchestra settings in four layers, and the effective view that names the layer of every value
Layers, later wins: default (defaults.py) < user (config.json orchestra) < project (version.yml, shared in git)
< personal (config.json orchestra.projects.<project key>). Profile aliases are refused in the project layer
"""
from __future__ import annotations

import copy
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Optional

from . import assign, config_backup, spend, store, style, version_block
from .defaults import DEFAULTS
from .project import ProjectInfo
from .runtimes.base import IDENTIFIER_PATTERN, PERMISSIONS_BYPASS, PERMISSIONS_SETTING
from .projectops_paths import config_file, work_dir

LAYER_DEFAULT = "default"
LAYER_USER = "user"
LAYER_PROJECT = "project"
LAYER_PERSONAL = "personal"
# Lowest to highest priority
LAYER_ORDER = (LAYER_DEFAULT, LAYER_USER, LAYER_PROJECT, LAYER_PERSONAL)

# config.json: this skill's section; "projects" inside it holds the personal layers, every other key is the user layer
SECTION_KEY = "orchestra"
PROJECTS_KEY = "projects"
# workers.<this>: profile aliases workers may run on (user-owned layers only)
ACCOUNTS_SETTING = "accounts_allowed"
# Machines this computer may give work to: user layer only, so a cloned repo can never point work at one
MACHINES_KEY = "machines"
# Optional override for tests and trials (path to a config.json)
CONFIG_PATH_ENV = "PRO_ORCHESTRA_CONFIG"
# version.yml: project layer, shared with the team
PROJECT_BLOCK_PATH = ("metadata", "template", "options", "orchestra")
# config.json usage-guard.profiles[].alias: the names the owner gave profiles
USAGE_GUARD_SECTION_KEY = "usage-guard"
# Default profile alias form <provider>:<folder> where the folder is a dot folder (claude:.claude-b)
DEFAULT_ALIAS_MARKER = ":."
# config.json can hold tokens: new files are private, an existing file keeps its mode
PRIVATE_FILE_MODE = 0o600
# One lock for every config write: work/orchestra/config.json.lock
CONFIG_LOCK_FILE_NAME = "config.json"


class ConfigError(Exception):
    """A read or change that is refused: code is the JSON code, next_step says what to do about it"""

    def __init__(self, code: str, message: str, next_step: Optional[str] = None):
        super().__init__(message)
        self.code = code
        self.next_step = next_step


@dataclass
class Effective:
    values: dict
    sources: dict  # dotted leaf key > default | user | project | personal
    project_alias_keys: list = field(default_factory=list)  # keys of the project layer that hold a profile alias
    style: style.Style = field(default_factory=style.Style)  # merged apart: a later layer never loosens it
    assignments: assign.Assignments = field(default_factory=assign.Assignments)  # merged apart, like style

    def get(self, dotted_key: str, default=None):
        """Value at a dotted key (lead.succession), a copy; default when any part is missing"""
        node = self.values
        for part in dotted_key.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return copy.deepcopy(node)

    def leaf_rows(self) -> list:
        """[(dotted key, value, source)] for every leaf, in merge order"""
        rows: list = []
        self._collect_leaves(self.values, "", rows)
        return rows

    def _collect_leaves(self, node: dict, prefix: str, rows: list) -> None:
        for key, value in node.items():
            path = f"{prefix}{key}"
            if isinstance(value, dict) and value:
                self._collect_leaves(value, f"{path}.", rows)
            else:
                rows.append((path, copy.deepcopy(value), self.sources.get(path, LAYER_DEFAULT)))


def config_path() -> Path:
    override = os.environ.get(CONFIG_PATH_ENV)
    return Path(override).expanduser() if override else config_file()


# Reading

def load(info: ProjectInfo) -> Effective:
    """Merge the four layers for this project; layers 2 and 4 come from config.json, layer 3 only when version.yml exists"""
    whole = store.read_json(config_path(), {})
    section = _section_of(whole)
    projects = section.get(PROJECTS_KEY)
    personal_layer = projects.get(info.key) if isinstance(projects, dict) else None
    project_layer = _read_project_layer(info)
    project_layer.pop(MACHINES_KEY, None)
    own_layers = (_user_layer_of(section), personal_layer if isinstance(personal_layer, dict) else {})
    defaults = deep_merge(DEFAULTS, spend.preset_of(own_layers))
    layers = (defaults, own_layers[0], _tightening_only(project_layer), own_layers[1])
    work_style = style.merge([(LAYER_USER, layers[1].get(style.STYLE_KEY)), (LAYER_PERSONAL, layers[3].get(style.STYLE_KEY))],
                             project_layer.get(style.STYLE_KEY))
    assignments = assign.merge([layers[1], layers[3]], project_layer)
    apart = (style.STYLE_KEY, assign.ASSIGN_KEY, assign.MODEL_TIERS_KEY)
    layers = tuple({key: value for key, value in layer.items() if key not in apart} for layer in layers)
    values: dict = {}
    sources: dict = {}
    for layer_name, layer in zip(LAYER_ORDER, layers):
        _merge_into(values, _with_usable_effort(layer), layer_name, sources)
    return Effective(values, sources, _alias_keys_in(project_layer, _known_profile_aliases(whole)), work_style, assignments)


def _tightening_only(project_layer: dict) -> dict:
    """The shared layer may make worker settings stricter, never undo a user's choice: bypass and the account list are dropped
    Flow commands and unlimited profiles are dropped too: a cloned repo must not name command lines or agents this computer runs
    """
    project_layer = {key: value for key, value in project_layer.items() if key not in ("flow_commands", "unlimited_profiles", "spend")}
    workers = project_layer.get("workers")
    if not isinstance(workers, dict):
        return project_layer
    dropped = {ACCOUNTS_SETTING, "max_model", "auto_next"}
    if workers.get(PERMISSIONS_SETTING) == PERMISSIONS_BYPASS:
        dropped.add(PERMISSIONS_SETTING)
    return {**project_layer, "workers": {key: value for key, value in workers.items() if key not in dropped}}


def _with_usable_effort(layer: dict) -> dict:
    """workers.effort goes into every worker's call: a value that is no id (a number, a text with spaces) is left out of its layer"""
    workers = layer.get("workers")
    effort = workers.get("effort") if isinstance(workers, dict) else None
    if effort is None or (isinstance(effort, str) and IDENTIFIER_PATTERN.fullmatch(effort)):
        return layer
    return {**layer, "workers": {key: value for key, value in workers.items() if key != "effort"}}


def user_settings() -> dict:
    """The user layer alone (config.json orchestra without the personal layers)"""
    return copy.deepcopy(_user_layer_of(_section_of(store.read_json(config_path(), {}))))


def _section_of(whole: dict) -> dict:
    section = whole.get(SECTION_KEY)
    return section if isinstance(section, dict) else {}


def _user_layer_of(section: dict) -> dict:
    return {key: value for key, value in section.items() if key != PROJECTS_KEY}


def _read_project_layer(info: ProjectInfo) -> dict:
    if info.version_yml is None:
        return {}
    try:
        return version_block.read_block(info.version_yml, PROJECT_BLOCK_PATH)
    except version_block.VersionYmlFormatError as error:
        raise _unreadable_version_yml(info.version_yml, error) from error


def _unreadable_version_yml(path: Path, error: Exception) -> ConfigError:
    return ConfigError("version_yml_unreadable", f"{path}: {error}",
                       "fix the metadata.template.options.orchestra block of version.yml by hand "
                       "(keys on their own indented lines, no inline {...}), then run the command again")


# Merging

def _merge_into(target: dict, patch: dict, layer_name: Optional[str] = None, sources: Optional[dict] = None,
                prefix: str = "") -> None:
    """Recursive update: a mapping meeting a mapping is merged, anything else replaces; sources names the layer of each leaf"""
    for key, value in patch.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge_into(target[key], value, layer_name, sources, f"{path}.")
            continue
        target[key] = copy.deepcopy(value)
        if sources is not None:
            _forget_sources_under(sources, path)
            _record_leaf_sources(sources, path, value, layer_name)


def _forget_sources_under(sources: dict, path: str) -> None:
    for known in [known for known in sources if known == path or known.startswith(f"{path}.")]:
        del sources[known]


def _record_leaf_sources(sources: dict, path: str, value, layer_name: Optional[str]) -> None:
    if isinstance(value, dict) and value:
        for key, inner in value.items():
            _record_leaf_sources(sources, f"{path}.{key}", inner, layer_name)
    else:
        sources[path] = layer_name


def deep_merge(base: dict, patch: dict) -> dict:
    """base updated by patch (same rules as the layers), as a new mapping"""
    merged = copy.deepcopy(base)
    _merge_into(merged, patch)
    return merged


# Profile aliases (never in the project layer)

def _known_profile_aliases(whole: dict) -> set:
    section = whole.get(USAGE_GUARD_SECTION_KEY)
    profiles = section.get("profiles") if isinstance(section, dict) else None
    entries = profiles if isinstance(profiles, list) else []
    return {entry["alias"] for entry in entries if isinstance(entry, dict) and isinstance(entry.get("alias"), str)}


def _alias_keys_in(layer: dict, known_aliases: set) -> list:
    """Dotted keys whose text, or whose own name as a mapping key, is a usage-guard alias or has the <provider>:.<folder> form"""
    keys: list = []
    for key, text in _text_values(layer, ""):
        if (DEFAULT_ALIAS_MARKER in text or text in known_aliases) and key not in keys:
            keys.append(key)
    return keys


def _text_values(node, key: str) -> Iterator[tuple]:
    """(dotted key, text) for every string in a layer and every mapping key (the key itself as text); list items count under the list's key"""
    if isinstance(node, dict):
        for name, inner in node.items():
            path = f"{key}.{name}" if key else str(name)
            yield path, str(name)
            yield from _text_values(inner, path)
    elif isinstance(node, list):
        for inner in node:
            yield from _text_values(inner, key)
    elif isinstance(node, str):
        yield key, node


# Writing

def save_user(patch: dict) -> dict:
    """Merge patch into the user layer (config.json orchestra); returns the whole user layer"""
    _require_mapping(patch)
    if PROJECTS_KEY in patch:
        raise ConfigError("reserved_key", f"'{PROJECTS_KEY}' holds the personal layers; use the personal layer to change them",
                          "save the setting without the 'projects' key")
    return _user_layer_of(update_section(lambda section: deep_merge(section, patch)))


def remove_user_entry(key: str, name: str) -> bool:
    """Take one named entry out of a mapping of the user layer (merging a patch cannot delete); False when it is not there"""
    is_removed = False

    def without_entry(section: dict) -> dict:
        nonlocal is_removed
        entries = section.get(key)
        if not isinstance(entries, dict) or name not in entries:
            return section
        is_removed = True
        return {**section, key: {other: entry for other, entry in entries.items() if other != name}}

    update_section(without_entry)
    return is_removed


def save_personal(project_key: str, patch: dict) -> dict:
    """Merge patch into the personal layer of one project (config.json orchestra.projects.<key>); returns that layer"""
    _require_mapping(patch)
    if not isinstance(project_key, str) or not project_key:
        raise ConfigError("bad_patch", "project key must be non-empty text")

    def add_to_project(section: dict) -> dict:
        projects = section.get(PROJECTS_KEY)
        projects = projects if isinstance(projects, dict) else {}
        existing = projects.get(project_key)
        projects[project_key] = deep_merge(existing if isinstance(existing, dict) else {}, patch)
        return {**section, PROJECTS_KEY: projects}

    return update_section(add_to_project)[PROJECTS_KEY][project_key]


def save_project(info: ProjectInfo, patch: dict) -> dict:
    """Merge patch into the project layer (version.yml block); returns that layer. Profile aliases are refused"""
    _require_mapping(patch)
    if info.version_yml is None:
        raise ConfigError("no_version_yml", f"{info.root} has no version.yml, so there is no project layer to save to",
                          "save to the user or personal layer instead")
    _require_storable_in_version_yml(patch)
    alias_keys = _alias_keys_in(patch, _known_profile_aliases(_read_config_quietly()))
    if alias_keys:
        raise ConfigError("alias_in_project_config",
                          f"profile aliases must not go into version.yml (shared in git): {', '.join(alias_keys)}",
                          "save these keys to the user or personal layer instead")
    with _config_lock():
        try:
            merged = deep_merge(version_block.read_block(info.version_yml, PROJECT_BLOCK_PATH), patch)
            version_block.write_block(info.version_yml, PROJECT_BLOCK_PATH, merged)
        except version_block.VersionYmlFormatError as error:
            raise _unreadable_version_yml(info.version_yml, error) from error
    return merged


def _require_mapping(patch) -> None:
    if not isinstance(patch, dict):
        raise ConfigError("bad_patch", "settings to save must be a mapping of keys to values")


def _require_storable_in_version_yml(node, key: str = "") -> None:
    """Values the version.yml block can hold: text, numbers, booleans, null, lists of those, mappings of those"""
    if isinstance(node, dict):
        for name, inner in node.items():
            if not isinstance(name, str) or not name:
                raise ConfigError("bad_patch", f"keys must be non-empty text (under '{key}')")
            _require_storable_in_version_yml(inner, f"{key}.{name}" if key else name)
    elif isinstance(node, list):
        if any(not _is_plain_value(item) for item in node):
            raise ConfigError("bad_patch", f"'{key}': lists may hold only text, numbers, booleans and null")
    elif not _is_plain_value(node):
        raise ConfigError("bad_patch", f"'{key}': this value cannot be saved to version.yml")


def _is_plain_value(value) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def update_section(change: Callable[[dict], dict]) -> dict:
    """Parallel writers lose nothing. Under the config lock: read the whole file > new orchestra section from change(old) > backup > write (other keys kept)"""
    path = config_path()
    with _config_lock():
        whole = store.read_json(path, {})
        section = whole.get(SECTION_KEY)
        if section is not None and not isinstance(section, dict):
            raise ConfigError("config_section_invalid", f"{path}: '{SECTION_KEY}' is not a mapping",
                              f"fix or remove the '{SECTION_KEY}' key by hand; it is never overwritten")
        unchanged = copy.deepcopy(whole)
        whole[SECTION_KEY] = change(section or {})
        # Copy of the file first (only when the save changes something), so a bad save can be undone by hand
        if whole != unchanged:
            config_backup.backup_before_write(path)
        store.write_json(path, whole, file_mode=_config_file_mode(path))
        return whole[SECTION_KEY]


def _config_file_mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode) if path.exists() else PRIVATE_FILE_MODE


def _read_config_quietly() -> dict:
    """config.json for the alias check only: an unreadable file counts as empty (the check still has the :. form)"""
    try:
        return store.read_json(config_path(), {})
    except store.StoreError:
        return {}


def _config_lock():
    return store.locked(work_dir(store.SKILL_FOLDER_NAME, should_migrate=False) / CONFIG_LOCK_FILE_NAME)
