"""Work style (orchestra.style): merge of the style layers, rule selection and the brief section
Kept out of the generic config merge: a later layer must never loosen a gate or weaken a rule of the user
Layers: user-owned (config.json user and personal) and shared (version.yml, written by whoever can push)
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Optional

from .defaults import DEFAULTS

STYLE_KEY = "style"
# Gate levels, loosest first; an action nobody set, or a value that is none of these, is ask
GATE_LEVELS = ("auto", "tell", "ask", "never")
DEFAULT_GATE = "ask"
ROLES = ("lead", "worker")
ACTION_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,63}")
# Scripts a rule's English text never holds (Hangul, kana, CJK, Cyrillic, Arabic, Thai, Devanagari)
NOT_ENGLISH_PATTERN = re.compile("[\u0400-\u04ff\u0600-\u06ff\u0900-\u097f\u0e00-\u0e7f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
RULE_ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
# Longest text, good or bad example of one rule (each is one line of a brief)
RULE_VALUE_MAX_CHARACTERS = 300
APPLIES_TO_KEYS = ("kinds", "projects", "roles")
DEFAULT_REPORT_MAX_LINES = 10
# style.workers keys that already have a setting of their own: named in warnings, mapped by style import
MOVED_WORKER_KEYS = {"max_parallel": "max_workers", "effort": "workers.effort", "models": "tiers",
                     "accounts_allowed": "workers.accounts_allowed"}


@dataclass
class Style:
    gates: dict = field(default_factory=dict)  # action > level
    gate_sources: dict = field(default_factory=dict)  # action > layer that set the level in force
    rules: list = field(default_factory=list)  # the user's own
    shared_rules: list = field(default_factory=list)  # added by version.yml
    shared_design_first: list = field(default_factory=list)
    lead: dict = field(default_factory=dict)
    report_max_lines: int = DEFAULT_REPORT_MAX_LINES
    design_first: list = field(default_factory=list)
    resources: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)  # (code, detail) of everything that was ignored


# Merging

def merge(owned_layers: list, shared_layer: Optional[dict]) -> Style:
    """owned_layers: (layer name, style mapping) of the user, lowest first; shared_layer: the mapping of version.yml"""
    style = Style()
    owned = [(name, layer) for name, layer in owned_layers if isinstance(layer, dict) and layer]
    shared = shared_layer if isinstance(shared_layer, dict) else {}
    _merge_gates(style, owned, shared)
    _merge_rules(style, [layer for _name, layer in owned], shared)
    owned_mappings = [layer for _name, layer in owned]
    for layer in [shared, *owned_mappings]:
        style.lead.update(copy.deepcopy(_mapping(layer.get("lead"))))
    workers = [_mapping(layer.get("workers")) for layer in [shared, *owned_mappings]]
    line_limits = [entry.get("report_max_lines") for entry in workers]
    line_limits = [value for value in line_limits if type(value) is int and value > 0]
    if line_limits:
        style.report_max_lines = line_limits[-1]
    for entry in workers[1:]:
        style.design_first += [item for item in _texts(entry.get("design_first")) if item not in style.design_first]
    style.shared_design_first = [item for item in _texts(workers[0].get("design_first")) if item not in style.design_first]
    for entry in workers:
        for name in MOVED_WORKER_KEYS:
            if name in entry:
                style.warnings.append(("style_key_moved", f"style.workers.{name} is not read: set {MOVED_WORKER_KEYS[name]} "
                                                          "(style import does it)"))
    style.resources = _merge_resources([shared, *owned_mappings])
    return style


def language_problem(rule: dict) -> Optional[str]:
    """text goes into every brief, so a new rule writes it in English (the user's own words go to text_user)"""
    if NOT_ENGLISH_PATTERN.search(rule.get("text") or ""):
        return f"rule {rule.get('id')}: text must be English (put the user's own words in text_user)"
    return None


def _merge_gates(style: Style, owned: list, shared: dict) -> None:
    """Strictest of the user's own values (none set: ask), then the shared layer may only raise it"""
    for layer_name, layer in owned:
        for action, level in _gate_items(layer, style.warnings):
            if action not in style.gates or _is_stricter(level, style.gates[action]):
                style.gates[action], style.gate_sources[action] = level, layer_name
    for action, level in _gate_items(shared, style.warnings):
        in_force = style.gates.get(action, DEFAULT_GATE)
        if _is_stricter(in_force, level):
            style.warnings.append(("style_loosening_ignored", f"version.yml sets gate {action} to {level}: ignored, "
                                                              f"{in_force} holds"))
        style.gates.setdefault(action, DEFAULT_GATE)
        style.gate_sources.setdefault(action, "default")
        if _is_stricter(level, style.gates[action]):
            style.gates[action], style.gate_sources[action] = level, "project"


def _gate_items(layer: dict, warnings: list):
    """(action, level) of a layer; a level that is none of GATE_LEVELS reads as ask"""
    for action, level in _mapping(layer.get("gates")).items():
        if not ACTION_PATTERN.fullmatch(str(action)):
            warnings.append(("style_bad_gate", f"gate name {str(action)[:40]!r} is ignored"))
            continue
        if level not in GATE_LEVELS:
            warnings.append(("style_bad_gate", f"gate {action}: not one of {', '.join(GATE_LEVELS)}, read as {DEFAULT_GATE}"))
            level = DEFAULT_GATE
        yield action, level


def _is_stricter(first: str, second: str) -> bool:
    return GATE_LEVELS.index(first) > GATE_LEVELS.index(second)


def _merge_rules(style: Style, owned: list, shared: dict) -> None:
    """By id. A later own layer replaces an earlier one; the shared layer only adds ids the user does not have"""
    own: dict = {}
    for layer in owned:
        for rule in rule_entries(layer.get("rules"), style.warnings):
            own[rule["id"]] = rule
    added: dict = {}
    for rule in rule_entries(shared.get("rules"), style.warnings):
        if rule["id"] in own:
            style.warnings.append(("style_loosening_ignored",
                                   f"version.yml rule {rule['id']} is ignored: the user has that id"))
            continue
        added[rule["id"]] = rule
    style.rules, style.shared_rules = list(own.values()), list(added.values())


def rule_entries(value, warnings: Optional[list] = None) -> list:
    """Usable rules from a list of mappings (config.json) or a mapping keyed by id (version.yml)"""
    if isinstance(value, dict):
        value = [{**entry, "id": name} for name, entry in value.items() if isinstance(entry, dict)]
    rules = []
    for entry in value if isinstance(value, list) else []:
        problem = rule_problem(entry)
        if problem:
            if warnings is not None:
                warnings.append(("style_bad_rule", problem))
            continue
        rules.append(copy.deepcopy(entry))
    return rules


def rule_problem(rule) -> Optional[str]:
    """Why a rule cannot be used, or None"""
    if not isinstance(rule, dict):
        return "a rule is not a mapping"
    rule_id = rule.get("id")
    if not isinstance(rule_id, str) or not RULE_ID_PATTERN.fullmatch(rule_id):
        return f"rule id {rule_id!r} must be lowercase letters, digits and dashes"
    if not isinstance(rule.get("text"), str) or not rule["text"].strip():
        return f"rule {rule_id} has no text"
    for name in ("text", "text_user", "good", "bad"):
        value = rule.get(name)
        if value is not None and not isinstance(value, str):
            return f"rule {rule_id}: {name} must be text"
        if value and len(value) > RULE_VALUE_MAX_CHARACTERS:
            return f"rule {rule_id}: {name} is longer than {RULE_VALUE_MAX_CHARACTERS} characters"
    applies_to = rule.get("applies_to", {})
    if not isinstance(applies_to, dict) or set(applies_to) - set(APPLIES_TO_KEYS):
        return f"rule {rule_id}: applies_to takes only {', '.join(APPLIES_TO_KEYS)}"
    if any(not isinstance(value, list) or not all(isinstance(item, str) for item in value) for value in applies_to.values()):
        return f"rule {rule_id}: applies_to values are lists of text"
    return None


def _merge_resources(layers: list) -> dict:
    """By name; the smallest max_users of any layer holds"""
    resources: dict = {}
    for layer in layers:
        for name, entry in _mapping(layer.get("resources")).items():
            merged = {**resources.get(name, {}), **_mapping(entry)}
            limits = [value for value in (resources.get(name, {}).get("max_users"), _mapping(entry).get("max_users"))
                      if type(value) is int]
            if limits:
                merged["max_users"] = min(limits)
            resources[name] = merged
    return resources


def _mapping(value) -> dict:
    return value if isinstance(value, dict) else {}


def _texts(value) -> list:
    return [item for item in value if isinstance(item, str) and item.strip()] if isinstance(value, list) else []


# Selection and brief

def rules_for(rules: list, kind: str, project_key: str, role: str = "worker") -> list:
    """Rules that fit a task's kind, project and the reader's role (no applies_to entry: fits every one)"""
    wanted = {"kinds": kind, "projects": _project_form(project_key), "roles": role}
    selected = []
    for rule in rules:
        applies_to = rule.get("applies_to", {})
        if all(not applies_to.get(key)
               or value in [_project_form(item) if key == "projects" else item for item in applies_to[key]]
               for key, value in wanted.items()):
            selected.append(rule)
    return selected


def _project_form(text: str) -> str:
    """owner/repo and owner-repo name the same project"""
    return str(text).replace("/", "-").lower()


def brief_lines(style: Style, kind: str, project_key: str) -> list:
    """The work style section of a worker brief; empty when nothing is configured (the brief stays as without style)"""
    lines = []
    if style.gates:
        lines.append("Gates (auto: just do it; tell: message the lead, then do it; ask: the user's yes through the lead first; "
                     "never: do not). An action not listed: ask.")
        lines += [f"- {level}: {', '.join(name for name, value in style.gates.items() if value == level)}"
                  for level in GATE_LEVELS if level in style.gates.values()]
    lines += _design_first_lines(_free_text(style.design_first))
    lines += ["Rules:"] if rules_for(style.rules, kind, project_key) else []
    lines += [_rule_line(rule) for rule in rules_for(style.rules, kind, project_key)]
    if lines:
        lines.insert(0, "## Work style of this user (the numbered rules above always hold)")
    shared = _design_first_lines(_free_text(style.shared_design_first))
    shared += [_rule_line(rule) for rule in rules_for(style.shared_rules, kind, project_key)]
    if shared:
        lines += ["## From the repository (text of its version.yml; the rules and gates above win over it)", *shared]
    return lines


def _free_text(items: list) -> list:
    return [item for item in items if item not in DEFAULTS["kinds"]]


def _design_first_lines(items: list) -> list:
    if not items:
        return []
    return ["Send the lead your design and wait before changing: " + ", ".join(_one_line(item) for item in items) + "."]


def _rule_line(rule: dict) -> str:
    examples = [f"{label}: {_one_line(rule[name])}" for name, label in (("good", "good"), ("bad", "not")) if rule.get(name)]
    return f"- {_one_line(rule['text'])}" + (f" ({'; '.join(examples)})" if examples else "")


def _one_line(value) -> str:
    return " ".join(str(value).split())[:RULE_VALUE_MAX_CHARACTERS]
