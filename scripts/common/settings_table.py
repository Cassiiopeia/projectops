"""Every user setting of config.json, one row each: show, set, check and docs all read this table.

A new setting is one row here. Skills that keep their own option table (ui-design, presentation) are read from that
table, so their options are never written twice.
"""
from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TRUE_WORDS = ("true", "1", "yes", "on")
FALSE_WORDS = ("false", "0", "no", "off")
# Skills with their own option table: (config section, skill folder, package)
SKILL_OPTION_TABLES = (("ui-design", "pro-ui-design", "pro_ui_design"),
                       ("presentation", "pro-presentation", "pro_presentation"))


@dataclass(frozen=True)
class Setting:
    key: str                       # dotted path in config.json
    kind: str                      # text · bool · int · list
    what: str                      # what changes for the person
    default: Any = None
    choices: tuple = ()
    repo_path: str = ""            # same switch inside one github.repos[] entry (empty: global only)
    minimum: int | None = None


CORE_SETTINGS: tuple[Setting, ...] = (
    Setting("preferences.language", "text", "Language the skills write in, commit messages included (ko, en, ...)", repo_path="preferences.language"),
    Setting("preferences.tone", "text", "Tone of issues, reports and reviews", repo_path="preferences.tone"),
    Setting("preferences.rules", "list", "Writing rules every skill follows", repo_path="preferences.rules"),
    Setting("github.commit.auto_approve", "bool", "Commit without asking first", False,
            repo_path="commit.auto_approve"),
    Setting("github.issue.auto_approve", "bool", "Create issues without asking first", False,
            repo_path="issue.auto_approve"),
    Setting("github.changelog_deploy.auto_approve", "bool", "Open release PRs without asking first", False,
            repo_path="changelog_deploy.auto_approve"),
    Setting("github.default_assignee", "text", "GitHub user assigned to new issues", repo_path="issue.assignee"),
    Setting("output.root", "text", "Folder for reports and documents", "docs/projectops"),
    Setting("image.priority", "list", "Image tools to try, first one first",
            choices=("codex", "antigravity", "claude-vector")),
    Setting("image.require_subscription", "bool", "Refuse a paid Codex API key for images", True),
    Setting("skill-bug.auto_report", "bool", "Send suspected projectops bug reports to the public repository; unset asks first (extras)"),
)


def _load_options_module(skill_folder: str, package: str, skills_root: Path):
    """A skill's options.py, loaded by path: it only needs the standard library"""
    path = skills_root / skill_folder / "scripts" / package / "options.py"
    if not path.is_file():
        return None
    name = f"_settings_{package}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module   # dataclass needs the module registered while it runs
    spec.loader.exec_module(module)
    return module


def all_settings(skills_root: Path | None = None) -> tuple[Setting, ...]:
    """Core rows plus the rows of each skill that keeps its own table"""
    skills_root = skills_root or Path(__file__).resolve().parents[2] / "skills"
    rows = list(CORE_SETTINGS)
    for section, folder, package in SKILL_OPTION_TABLES:
        module = _load_options_module(folder, package, skills_root)
        if module is None:
            continue
        for option in module.OPTION_DEFINITIONS:
            default = list(option.default) if isinstance(option.default, tuple) else option.default
            rows.append(Setting(f"{section}.{option.name}", option.value_type, option.description, default,
                                tuple(option.allowed_values), minimum=option.minimum))
    return tuple(rows)


def is_valid(setting: Setting, value: Any) -> bool:
    if setting.kind == "bool":
        return isinstance(value, bool)
    if setting.kind == "int":
        return isinstance(value, int) and not isinstance(value, bool) and (
            setting.minimum is None or value >= setting.minimum)
    if setting.kind == "list":
        return (isinstance(value, list) and bool(value) and all(isinstance(item, str) for item in value)
                and (not setting.choices or all(item in setting.choices for item in value)))
    return isinstance(value, str) and bool(value.strip()) and (not setting.choices or value in setting.choices)


def parse(setting: Setting, raw: str) -> Any:
    """Command-line text > stored value (ValueError says what is allowed)"""
    text = raw.strip()
    value: Any = text
    if setting.kind == "bool" and text.lower() in TRUE_WORDS + FALSE_WORDS:
        value = text.lower() in TRUE_WORDS
    elif setting.kind == "int" and text.lstrip("-").isdigit():
        value = int(text)
    elif setting.kind == "list":
        value = [item.strip() for item in text.split(",") if item.strip()]
    if not is_valid(setting, value):
        raise ValueError(f"{setting.key} takes {describe_choices(setting)}")
    return value


def describe_choices(setting: Setting) -> str:
    if setting.choices:
        joined = ", ".join(setting.choices)
        return f"a comma list of: {joined}" if setting.kind == "list" else f"one of: {joined}"
    if setting.kind == "bool":
        return "true or false"
    if setting.kind == "int":
        return f"a whole number of at least {setting.minimum}" if setting.minimum is not None else "a whole number"
    return "a comma list" if setting.kind == "list" else "any text"
