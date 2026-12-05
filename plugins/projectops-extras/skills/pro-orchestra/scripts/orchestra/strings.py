"""Human text for summaries: language choice (ko or en) and dotted-key lookup in i18n/<language>.json"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from .projectops_paths import config_file

I18N_FOLDER = Path(__file__).resolve().parent / "i18n"
SUPPORTED_LANGUAGES = ("en", "ko")
DEFAULT_LANGUAGE = "en"
# POSIX order: the first one that is set decides, even when it is C or en_US
LOCALE_ENVIRONMENT_NAMES = ("LC_ALL", "LC_MESSAGES", "LANG")


def language(cli_value: Optional[str]) -> str:
    """--lang > preferences.language in config.json > first set of LC_ALL / LC_MESSAGES / LANG > en"""
    if cli_value:
        return _to_supported(cli_value)
    configured = _configured_language()
    if configured:
        return _to_supported(configured)
    for name in LOCALE_ENVIRONMENT_NAMES:
        value = os.environ.get(name, "")
        if value:
            return _to_supported(value)
    return DEFAULT_LANGUAGE


def _to_supported(value: str) -> str:
    return "ko" if value.lower().startswith("ko") else DEFAULT_LANGUAGE


def _configured_language() -> Optional[str]:
    try:
        whole = json.loads(config_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    preferences = whole.get("preferences") if isinstance(whole, dict) else None
    configured = preferences.get("language") if isinstance(preferences, dict) else None
    return configured if isinstance(configured, str) and configured else None


class Strings:
    def __init__(self, language_code: str):
        self.language = language_code if language_code in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE
        self.table = _load_catalog(self.language)
        self.fallback = self.table if self.language == DEFAULT_LANGUAGE else _load_catalog(DEFAULT_LANGUAGE)

    def text(self, path: str, **params) -> str:
        """Dotted key > formatted string; a key missing in this language falls back to English, then to the key itself"""
        template = _lookup(self.table, path) or _lookup(self.fallback, path) or path
        try:
            return template.format(**params)
        except (KeyError, IndexError, ValueError):
            return template


def _load_catalog(language_code: str) -> dict:
    return json.loads((I18N_FOLDER / f"{language_code}.json").read_text(encoding="utf-8"))


def _lookup(table: dict, path: str) -> Optional[str]:
    node = table
    for part in path.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node if isinstance(node, str) else None
