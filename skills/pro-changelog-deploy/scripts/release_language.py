"""Release language: note language (same rule as the workflow) · note headings · store languages · fixed store text (#977)
All 3 canonical sources are repo values CI reads (version.yml language · store_locales*, workflow env STORE_WHATS_NEW_OVERRIDE)
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from common.repo_language import read_team_language

# Headings for repos without the workflow catalog (same values as .github/scripts/i18n/{ko,en}.json — a test compares them)
BUILT_IN_HEADINGS = {
    "ko": {"heading": "릴리스 노트", "feat": "새 기능", "fix": "버그 수정",
           "improve": "개선", "docs": "문서", "etc": "기타"},
    "en": {"heading": "Release notes", "feat": "New features", "fix": "Bug fixes",
           "improve": "Improvements", "docs": "Documentation", "etc": "Other"},
}
# Catalog key > heading slot name
CATALOG_HEADING_KEYS = {"heading": "release_notes.heading", "feat": "release_notes.section.feat",
                        "fix": "release_notes.section.fix", "improve": "release_notes.section.improve",
                        "docs": "release_notes.section.docs", "etc": "release_notes.section.etc"}
# Same as i18n.messages: en if the file is missing, ko if the file exists without the key (keeps existing repo wording)
NO_VERSION_YML_LANGUAGE = "en"
NO_LANGUAGE_KEY_LANGUAGE = "ko"
STORE_LOCALE_KEYS = ("store_locales", "store_locales_ios", "store_locales_play")
# Switchboard file whose whats_new.fixed pins the store text (store_deploy_config.py resolve turns it into STORE_WHATS_NEW_OVERRIDE)
STORE_DEPLOY_CONFIG_NAME = "store-deploy.json"
# Fixed store text in workflow env: STORE_WHATS_NEW_OVERRIDE: "..."
FIXED_WHATS_NEW_PATTERN = re.compile(r"^\s+STORE_WHATS_NEW_OVERRIDE:\s*[\"'](.*)[\"']\s*(?:#.*)?$", re.M)


def load_headings(project_root: Path) -> dict:
    """Repo workflow catalog (if present) > built-in table. language > heading slot"""
    catalog_dir = project_root / ".github" / "scripts" / "i18n"
    headings = {}
    for catalog_file in sorted(catalog_dir.glob("*.json")) if catalog_dir.is_dir() else []:
        try:
            catalog = json.loads(catalog_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(catalog, dict) and all(key in catalog for key in CATALOG_HEADING_KEYS.values()):
            headings[catalog_file.stem] = {name: catalog[key] for name, key in CATALOG_HEADING_KEYS.items()}
    return headings or BUILT_IN_HEADINGS


def _normalize_language(value: str, supported: list[str]) -> str:
    """ko-KR · ko_KR · KO > supported code. en if unknown (same rule as i18n.messages.normalize)"""
    code = value.strip().split(".")[0].replace("_", "-")
    by_lower = {name.lower(): name for name in supported}
    if code.lower() in by_lower:
        return by_lower[code.lower()]
    return by_lower.get(code.split("-")[0].lower(), NO_VERSION_YML_LANGUAGE)


def resolve_notes_language(project_root: Path, headings: dict) -> tuple[str, str]:
    """(note language, source). source: version.yml | version.yml_default | no_version_yml"""
    if not (project_root / "version.yml").is_file():
        return NO_VERSION_YML_LANGUAGE, "no_version_yml"
    team_language = read_team_language(project_root)
    if not team_language:
        return NO_LANGUAGE_KEY_LANGUAGE, "version.yml_default"
    return _normalize_language(team_language, sorted(headings)), "version.yml"


def _read_locale_list(version_yml_text: str, key: str) -> list[str] | None:
    """options.<key> inline array (comment lines excluded, as written). None if the key is missing"""
    for line in version_yml_text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        matched = re.match(rf"^\s+{key}:\s*\[([^\]]*)\]", line)
        if matched:
            locales = [item.strip().strip("\"'") for item in matched.group(1).split(",")]
            return list(dict.fromkeys(locale for locale in locales if locale))
    return None


def _language_of(locale: str) -> str:
    """ko-KR · zh-Hans · en_US > ko · zh · en"""
    return locale.replace("_", "-").split("-")[0].lower()


def _fixed_whats_new(project_root: Path) -> list[dict]:
    """Fixed store text in store-deploy.json (whats_new.fixed) and in workflow env (empty values excluded) > [{workflow, text}]
    A config text of None means the default sentence of store_deploy_config.py applies
    """
    found = _fixed_whats_new_in_config(project_root)
    workflow_dir = project_root / ".github" / "workflows"
    for workflow_file in sorted(workflow_dir.glob("*.y*ml")) if workflow_dir.is_dir() else []:
        try:
            text = workflow_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for matched in FIXED_WHATS_NEW_PATTERN.finditer(text):
            if matched.group(1).strip():
                found.append({"workflow": workflow_file.name, "text": matched.group(1).strip()})
    return found


def _fixed_whats_new_in_config(project_root: Path) -> list[dict]:
    """whats_new.fixed in .github/config/store-deploy.json > [{workflow: file name, text: its text or None for the default}]"""
    try:
        config = json.loads((project_root / ".github" / "config" / STORE_DEPLOY_CONFIG_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    section = config.get("whats_new") if isinstance(config, dict) else None
    if not isinstance(section, dict) or section.get("fixed") is not True:
        return []
    text = section.get("text")
    return [{"workflow": STORE_DEPLOY_CONFIG_NAME, "text": text.strip() if isinstance(text, str) and text.strip() else None}]


def collect_store_languages(project_root: Path, notes_language: str) -> dict:
    """Store language setup: 3 lists · default language · translation targets · fixed text"""
    version_yml = project_root / "version.yml"
    text = version_yml.read_text(encoding="utf-8", errors="replace") if version_yml.is_file() else ""
    lists = {key: _read_locale_list(text, key) for key in STORE_LOCALE_KEYS}
    all_locales = list(dict.fromkeys(locale for values in lists.values() if values for locale in values))
    base_locale = next((values[0] for values in lists.values() if values), None)
    # Every language other than the note language (default included — if the note is not in the default language, it must be translated too so the store gets the right text)
    translation_targets = [locale for locale in all_locales if _language_of(locale) != notes_language]
    return {
        "locales": lists["store_locales"], "locales_ios": lists["store_locales_ios"],
        "locales_play": lists["store_locales_play"],
        "base_locale": base_locale,
        "translation_targets": translation_targets,
        "fixed_whats_new": _fixed_whats_new(project_root),
    }


def collect_release_language(project_root: Path) -> dict:
    """release_language block of detect-release-context"""
    headings = load_headings(project_root)
    notes_language, source = resolve_notes_language(project_root, headings)
    return {
        "notes_language": notes_language,
        "notes_language_source": source,
        "headings": headings.get(notes_language) or BUILT_IN_HEADINGS[NO_VERSION_YML_LANGUAGE],
        "store": collect_store_languages(project_root, notes_language),
    }
