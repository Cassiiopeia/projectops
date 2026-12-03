"""Provider registry: id > module (or object) with ID, LABEL, discover, profile_for_path, locate_credential, fetch
Adding a provider = one file in this folder + one entry in SUPPORTED.
"""
from __future__ import annotations

from . import antigravity, claude, codex, copilot, cursor, grok, kimi, minimax, unsupported, zai

SUPPORTED = (claude, codex, antigravity, copilot, cursor, grok, kimi, minimax, zai)
REGISTRY = {provider.ID: provider for provider in (*SUPPORTED, *unsupported.PROVIDERS)}
# Providers whose profiles are folders, so a user can add another folder of the same tool
FOLDER_PROVIDERS = ("claude", "codex", "antigravity", "kimi")


def get(provider_id: str):
    return REGISTRY.get(provider_id)


def is_supported(provider_id: str) -> bool:
    return any(provider.ID == provider_id for provider in SUPPORTED)
