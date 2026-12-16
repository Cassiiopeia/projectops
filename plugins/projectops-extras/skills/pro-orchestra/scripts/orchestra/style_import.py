"""style import: a JSON style (or a markdown list) as a patch of the user layer; nothing is written here"""
from __future__ import annotations

import json
import re

from . import assign, style
from .runtimes.base import IDENTIFIER_PATTERN

# Tiers a single "default" worker model stands for (design and review kinds keep the top tier)
DEFAULT_MODEL_TIERS = ("mid", "low")
MARKDOWN_ITEM_PATTERN = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.+)$")
# Words of a markdown item that make its rule id
ID_WORDS = 4


class ImportProblem(Exception):
    """The file cannot become a style"""


def read(text: str, is_markdown: bool) -> tuple:
    """(style mapping, names of other top-level keys that are not read)
    JSON {"style": {...}} or the style object itself, else one rule per markdown list item
    """
    if is_markdown:
        return {"rules": _markdown_rules(text)}, {}
    try:
        parsed = json.loads(text)
    except ValueError as error:
        raise ImportProblem(f"not valid JSON: {error}") from error
    others = {name: value for name, value in parsed.items() if name != style.STYLE_KEY} if isinstance(parsed, dict) else {}
    if isinstance(parsed, dict) and isinstance(parsed.get(style.STYLE_KEY), dict):
        parsed = parsed[style.STYLE_KEY]
    else:
        others = {}
    if not isinstance(parsed, dict):
        raise ImportProblem("the file does not hold a style object")
    return parsed, others


def _markdown_rules(text: str) -> list:
    rules, used = [], set()
    for line in text.splitlines():
        matched = MARKDOWN_ITEM_PATTERN.match(line)
        if not matched:
            continue
        item = " ".join(matched.group(1).split())[:style.RULE_VALUE_MAX_CHARACTERS]
        base = "-".join(re.findall(r"[a-z0-9]+", item.lower())[:ID_WORDS])[:48] or "rule"
        rule_id, number = base, 1
        while rule_id in used:
            number += 1
            rule_id = f"{base}-{number}"
        used.add(rule_id)
        rules.append({"id": rule_id, "text": item})
    return rules


def extra_settings(others: dict) -> tuple:
    """(patch, names that are not read) from the other top-level keys of an import file: assign and model_tiers"""
    patch = {name: others[name] for name in (assign.ASSIGN_KEY, assign.MODEL_TIERS_KEY) if name in others}
    problems = assign.merge([patch], {}).problems
    if problems:
        raise ImportProblem("; ".join(problems))
    return patch, sorted(set(others) - set(patch))


def to_user_patch(imported: dict) -> tuple:
    """(patch of the user layer, notes): style.workers keys that have an existing setting go there"""
    imported = json.loads(json.dumps(imported))
    patch: dict = {}
    notes: list = []
    workers = imported.get("workers")
    if isinstance(workers, dict):
        _move_worker_keys(workers, patch, notes)
        if not workers:
            imported.pop("workers")
    problems = [problem for problem in (style.rule_problem(rule) for rule in imported.get("rules") or []) if problem]
    if problems:
        raise ImportProblem("; ".join(problems))
    bad_gates = [name for name, level in (imported.get("gates") or {}).items() if level not in style.GATE_LEVELS]
    if bad_gates:
        raise ImportProblem(f"gates {', '.join(bad_gates)}: the level is one of {', '.join(style.GATE_LEVELS)}")
    patch[style.STYLE_KEY] = imported
    return patch, notes


def _move_worker_keys(workers: dict, patch: dict, notes: list) -> None:
    max_parallel = workers.pop("max_parallel", None)
    if type(max_parallel) is int and max_parallel > 0:
        patch["max_workers"] = max_parallel
        notes.append(f"workers.max_parallel > max_workers {max_parallel}")
    effort = workers.pop("effort", None)
    if isinstance(effort, str) and IDENTIFIER_PATTERN.fullmatch(effort):
        patch.setdefault("workers", {})["effort"] = effort
        notes.append(f"workers.effort > workers.effort {effort}")
    models = workers.pop("models", None)
    for name, model in (models.items() if isinstance(models, dict) else []):
        if name == "default" and isinstance(model, str) and ":" in model:
            patch["tiers"] = {tier: model for tier in DEFAULT_MODEL_TIERS}
            notes.append(f"workers.models.default > tiers {', '.join(DEFAULT_MODEL_TIERS)}: {model}")
        else:
            notes.append(f"workers.models.{name} skipped: no setting reads it")
    accounts = workers.pop("accounts_allowed", None)
    if isinstance(accounts, list) and accounts and all(isinstance(alias, str) for alias in accounts):
        patch.setdefault("workers", {})["accounts_allowed"] = accounts
        notes.append(f"workers.accounts_allowed > workers.accounts_allowed ({len(accounts)})")
