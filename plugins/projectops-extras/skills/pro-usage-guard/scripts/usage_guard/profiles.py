"""Profile list = discovered (every run) + extra_paths + saved profiles (alias); lookup by alias, path or agent name
A saved profile matches a discovered one by provider + identity (folder or credential locator).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import config, providers
from .snapshot import ProfileRef

PASEO_CONFIG_PARTS = (".paseo", "config.json")
# Claude Code state file inside a config folder (holds oauthAccount, no tokens)
CLAUDE_STATE_FILE_NAME = ".claude.json"
# ProfileRef.note of a folder discovered only from this process's CLAUDE_CONFIG_DIR
CLAUDE_CONFIG_DIR_NOTE = "CLAUDE_CONFIG_DIR"
# Paseo provider env variable that points a provider at a profile folder, per provider
PASEO_FOLDER_ENV = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME"}


@dataclass(frozen=True)
class Profile:
    ref: ProfileRef
    alias: str
    is_saved: bool

    @property
    def provider(self) -> str:
        return self.ref.provider

    @property
    def identity(self) -> str:
        return identity_of(self.ref)


def identity_of(ref: ProfileRef) -> str:
    """Folder or credential file; env/keychain logins use their locator note; else the default alias"""
    return ref.path or ref.note or ref.default_alias


def normalize_path(text: str | None) -> str | None:
    if not text:
        return None
    if ":" in text and not Path(text).expanduser().is_absolute():
        return text  # locator such as keychain:cursor-access-token or env:NAME
    return str(Path(text).expanduser())


def collect(section: dict) -> list[Profile]:
    refs: dict[tuple, ProfileRef] = {}
    for provider in providers.REGISTRY.values():
        for ref in provider.discover():
            refs.setdefault((ref.provider, identity_of(ref)), ref)
    for provider_id, paths in config.extra_paths(section).items():
        provider = providers.get(provider_id)
        for path in paths if provider else []:
            ref = provider.profile_for_path(normalize_path(path), source="extra_path")
            refs.setdefault((ref.provider, identity_of(ref)), ref)
    aliases: dict[tuple, str] = {}
    for entry in config.saved_profiles(section):
        provider = providers.get(str(entry.get("provider")))
        if not provider:
            continue
        key = (provider.ID, normalize_path(entry.get("path")) or "")
        if key not in refs:
            ref = provider.profile_for_path(key[1], source="saved") if key[1] else None
            if ref is None:
                continue
            refs[(ref.provider, identity_of(ref))] = ref
            key = (ref.provider, identity_of(ref))
        aliases[key] = str(entry["alias"])
    return [Profile(ref, aliases.get(key, ref.default_alias), key in aliases) for key, ref in refs.items()]


def find(profiles: list[Profile], target: str) -> Profile | None:
    """Alias, default alias (<provider>:<folder>) or the folder/credential path"""
    path = normalize_path(target)
    for matcher in (lambda item: item.alias == target, lambda item: item.ref.default_alias == target,
                    lambda item: item.identity == path):
        found = next((item for item in profiles if matcher(item)), None)
        if found:
            return found
    return None


def find_session_profile(profiles: list[Profile], folder: str) -> Profile | None:
    """This session's config folder > its profile; a folder known only through CLAUDE_CONFIG_DIR (Orca, Paseo homes)
    takes the listed profile signed in to the same account, so that profile's rules apply"""
    found = find(profiles, folder)
    if found and (found.is_saved or found.ref.note != CLAUDE_CONFIG_DIR_NOTE):
        return found
    others = [item for item in profiles if item is not found]
    return find_same_account(others, folder) or found


def find_same_account(profiles: list[Profile], folder: str) -> Profile | None:
    """Claude folder > the Claude profile signed in to the same account (oauthAccount.accountUuid)"""
    account = claude_account_id(folder)
    if not account:
        return None
    return next((item for item in profiles if item.provider == "claude" and item.ref.path
                 and claude_account_id(item.ref.path) == account), None)


def claude_account_id(folder: str) -> str | None:
    """accountUuid from <folder>/.claude.json, or <folder>.json beside it (~/.claude > ~/.claude.json)"""
    base = Path(folder).expanduser()
    for candidate in (base / CLAUDE_STATE_FILE_NAME, base.with_name(base.name + ".json")):
        try:
            account = json.loads(candidate.read_text(encoding="utf-8")).get("oauthAccount") or {}
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(account, dict) and account.get("accountUuid"):
            return str(account["accountUuid"])
    return None


def find_agent(profiles: list[Profile], section: dict, agent: str) -> tuple[Profile | None, str]:
    """"tool:name" > profile via agent_map, then (Paseo only) the provider's folder env in ~/.paseo/config.json"""
    tool, _, name = agent.partition(":")
    mapped = config.agent_map(section).get(tool, {}).get(name)
    if mapped:
        return find(profiles, mapped), "agent_map"
    if tool == "paseo":
        folder = _paseo_provider_folder(name)
        if folder:
            return find(profiles, folder), "paseo_config"
    return None, "unmapped"


def _paseo_provider_folder(name: str) -> str | None:
    """Paseo provider > folder: env CLAUDE_CONFIG_DIR / CODEX_HOME, or the built-in provider's default folder"""
    try:
        data = json.loads(Path.home().joinpath(*PASEO_CONFIG_PARTS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    entries = data.get("agents", {}).get("providers", {}) if isinstance(data, dict) else {}
    entry = entries.get(name) if isinstance(entries, dict) else None
    entry = entry if isinstance(entry, dict) else {}
    base_provider = str(entry.get("extends") or name)
    defaults = {"claude": Path.home() / ".claude", "codex": Path.home() / ".codex"}
    folder = _paseo_folder_env(entry, base_provider)
    if folder:
        return str(folder)
    # "" pins the default folder of the base CLI (the folder path itself as a value loses the login)
    if folder is not None:
        return str(defaults[base_provider]) if base_provider in defaults else None
    return str(defaults[name]) if name in defaults else None


def _paseo_folder_env(entry: dict, base_provider: str) -> str | None:
    """The folder variable the provider entry sets, "" included; None when it sets none"""
    env_name = PASEO_FOLDER_ENV.get(base_provider)
    env = entry.get("env")
    return env.get(env_name) if env_name and isinstance(env, dict) else None


def agents_for_profile(profile: Profile, section: dict) -> dict[str, list[str]]:
    """Reverse-map a profile to tool agent names ({paseo: [...], orca: [...]}) via agent_map and ~/.paseo/config.json"""
    found: dict[str, list[str]] = {}
    aliases = {profile.alias, profile.ref.default_alias}
    for tool, names in config.agent_map(section).items():
        for name, target in names.items():
            if target in aliases:
                found.setdefault(tool, [])
                if name not in found[tool]:
                    found[tool].append(name)
    try:
        data = json.loads(Path.home().joinpath(*PASEO_CONFIG_PARTS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    entries = data.get("agents", {}).get("providers", {}) if isinstance(data, dict) else {}
    paseo_names = list(entries.keys()) if isinstance(entries, dict) else []
    for builtin in ("claude", "codex"):
        if builtin not in paseo_names:
            paseo_names.append(builtin)
    # A provider that sets no folder variable inherits whatever the Paseo daemon had, so pinned ones come first
    def is_inheriting(name: str) -> bool:
        entry = entries.get(name) if isinstance(entries, dict) else None
        entry = entry if isinstance(entry, dict) else {}
        return _paseo_folder_env(entry, str(entry.get("extends") or name)) is None

    for name in sorted(paseo_names, key=is_inheriting):
        folder = normalize_path(_paseo_provider_folder(name))
        if folder and folder == profile.identity:
            found.setdefault("paseo", [])
            if name not in found["paseo"]:
                found["paseo"].append(name)
    return found
