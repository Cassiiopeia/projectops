"""Style commands of orchestra_cli: add, list, remove, gate, import. Writes go to the user layer under the config lock"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from . import config, project, strings, style, style_guard, style_import
from .text_input import MAX_TEXT_FILE_BYTES, add_text_source, text_or_file
from .refusal import Refusal

# Words two rules must share (and this share of the shorter one) before the new one is shown beside the old one
RELATED_MIN_WORDS = 3
RELATED_MIN_SHARE = 0.4


def _refused(texts: strings.Strings, code: str, **params) -> dict:
    return {"ok": False, "code": code, "summary": texts.text(f"style.{code}", **params)}


def _texts_of(args) -> strings.Strings:
    return strings.Strings(strings.language(args.lang))


def _user_rules() -> list:
    stored = config.user_settings().get(style.STYLE_KEY)
    return style.rule_entries(stored.get("rules") if isinstance(stored, dict) else None)


def _update_style(change) -> None:
    """change(style mapping) edits it in place, inside the config lock"""
    def apply(section: dict) -> dict:
        stored = section.get(style.STYLE_KEY)
        stored = dict(stored) if isinstance(stored, dict) else {}
        change(stored)
        return {**section, style.STYLE_KEY: stored}

    config.update_section(apply)


def _rules_as_list(stored: dict) -> list:
    """The stored rules as a list, whatever form they were written in (entries that are not usable are kept)"""
    rules = stored.get("rules")
    if isinstance(rules, dict):
        return [{**entry, "id": name} for name, entry in rules.items() if isinstance(entry, dict)]
    return list(rules) if isinstance(rules, list) else []


# add

def cmd_add(args) -> dict:
    texts = _texts_of(args)
    rule = {"id": args.id}
    for name in ("text", "text_user", "good", "bad"):
        value = text_or_file(getattr(args, name), getattr(args, f"{name}_file"))
        if isinstance(value, Refusal):
            return _refused(texts, "bad_rule", problem=f"{name}: {value.params.get('problem')}")
        if value:
            rule[name] = " ".join(value.split())
    applies_to = {key: _split(getattr(args, key)) for key in style.APPLIES_TO_KEYS if _split(getattr(args, key))}
    if applies_to:
        rule["applies_to"] = applies_to
    kind = style_guard.sensitive_kind(rule)
    if kind:
        return _refused(texts, "sensitive_text", kind=kind)
    problem = style.rule_problem(rule) or style.language_problem(rule)
    if problem:
        return _refused(texts, "bad_rule", problem=problem)
    existing = _user_rules()
    same = next((other for other in existing if other["id"] == rule["id"]), None)
    if same and not args.replace:
        return {**_refused(texts, "rule_exists", id=rule["id"], text=same["text"]), "rules": [same],
                "next": "to change it, run the same command with --replace"}
    related = [other for other in existing if other["id"] != rule["id"] and _is_related(rule, other)]
    if related and not args.yes:
        return {**_refused(texts, "related_rules", ids=", ".join(other["id"] for other in related)),
                "rules": related, "next": "if both should hold, add --yes; else remove or replace the old one"}

    def put(stored: dict) -> None:
        rules = _rules_as_list(stored)
        position = next((index for index, other in enumerate(rules) if other.get("id") == rule["id"]), None)
        if position is None:
            rules.append(rule)
        else:
            rules[position] = rule
        stored["rules"] = rules

    _update_style(put)
    return {"ok": True, "code": "ok", "summary": texts.text("style.added", id=rule["id"], text=rule["text"])}


def _split(value) -> list:
    return [item.strip() for item in (value or "").split(",") if item.strip()]


def _is_related(first: dict, second: dict) -> bool:
    words = [set(re.findall(r"\w{2,}", rule["text"].lower())) for rule in (first, second)]
    shared = words[0] & words[1]
    return len(shared) >= RELATED_MIN_WORDS and len(shared) >= RELATED_MIN_SHARE * min(map(len, words))


# list, remove, gate

def cmd_list(args) -> dict:
    """The style that is in force for this folder's project (all layers), or only what fits --kind"""
    texts = _texts_of(args)
    info = project.detect(Path.cwd())
    in_force = config.load(info).style
    rules, shared_rules = in_force.rules, in_force.shared_rules
    if args.kind:
        rules, shared_rules = (style.rules_for(group, args.kind, info.key, args.role) for group in (rules, shared_rules))
    gates = ", ".join(f"{name}={level}" for name, level in in_force.gates.items()) or "-"
    answer = {"ok": True, "code": "ok", "project": info.key, "gates": in_force.gates, "gate_sources": in_force.gate_sources,
              "rules": rules, "repository_rules": shared_rules,
              "lead": in_force.lead, "report_max_lines": in_force.report_max_lines,
              "design_first": in_force.design_first, "resources": in_force.resources,
              "summary": texts.text("style.listed", count=len(rules) + len(shared_rules), gates=gates)}
    if in_force.warnings:
        answer["warnings"] = [detail for _code, detail in in_force.warnings]
    return answer


def cmd_remove(args) -> dict:
    texts = _texts_of(args)
    if not any(rule["id"] == args.id for rule in _user_rules()):
        return _refused(texts, "no_such_rule", id=args.id)

    def drop(stored: dict) -> None:
        stored["rules"] = [rule for rule in _rules_as_list(stored) if rule.get("id") != args.id]

    _update_style(drop)
    return {"ok": True, "code": "ok", "summary": texts.text("style.removed", id=args.id)}


def cmd_gate(args) -> dict:
    texts = _texts_of(args)
    if style_guard.sensitive_kind(args.action) or not style.ACTION_PATTERN.fullmatch(args.action):
        return _refused(texts, "bad_rule", problem="an action is lowercase letters, digits and underscores")

    def put(stored: dict) -> None:
        stored["gates"] = {**(stored.get("gates") or {}), args.action: args.level}

    _update_style(put)
    return {"ok": True, "code": "ok", "summary": texts.text("style.gate_set", action=args.action, level=args.level)}


# import

def cmd_import(args) -> dict:
    """Preview, and with --yes write: settings are merged, rules replace those with the same id"""
    texts = _texts_of(args)
    path = Path(args.file).expanduser()
    try:
        if path.stat().st_size > MAX_TEXT_FILE_BYTES:
            return _refused(texts, "bad_import", problem=f"larger than {MAX_TEXT_FILE_BYTES // 1024} KB")
        imported, others = style_import.read(path.read_text(encoding="utf-8-sig"), path.suffix.lower() == ".md")
        kind = style_guard.sensitive_kind([imported, others])
        if kind:
            return _refused(texts, "sensitive_text", kind=kind)
        patch, notes = style_import.to_user_patch(imported)
        problems = [problem for problem in map(style.language_problem, patch[style.STYLE_KEY].get("rules") or []) if problem]
        if problems:
            return _refused(texts, "bad_import", problem="; ".join(problems))
        extra, unread = style_import.extra_settings(others)
        patch.update(extra)
        notes += [f"{name}: {len(value)} entries" for name, value in extra.items()]
        notes += [f"{name} skipped: not a setting style import reads" for name in unread]
    except (OSError, UnicodeDecodeError, style_import.ImportProblem) as error:
        return _refused(texts, "bad_import", problem=getattr(error, "strerror", None) or str(error))
    new_style = patch[style.STYLE_KEY]
    rules = new_style.pop("rules", [])
    known = {rule["id"] for rule in _user_rules()}
    preview = {"rules": rules, "gates": new_style.get("gates", {}), "moved": notes,
               "replaced_ids": [rule["id"] for rule in rules if rule["id"] in known]}
    if not args.yes:
        return {"ok": True, "code": "preview", **preview,
                "summary": texts.text("style.preview", count=len(rules), gates=len(preview["gates"])),
                "next": "show these to the user; after a yes run the same command with --yes"}

    def apply(section: dict) -> dict:
        stored = section.get(style.STYLE_KEY)
        stored = stored if isinstance(stored, dict) else {}
        merged = config.deep_merge(stored, new_style)
        kept = {rule.get("id"): rule for rule in _rules_as_list(stored)}
        kept.update({rule["id"]: rule for rule in rules})
        if kept:
            merged["rules"] = list(kept.values())
        others = {key: value for key, value in patch.items() if key != style.STYLE_KEY}
        return {**config.deep_merge(section, others), style.STYLE_KEY: merged}

    config.update_section(apply)
    return {"ok": True, "code": "ok", **preview,
            "summary": texts.text("style.imported", count=len(rules), gates=len(preview["gates"]))}


# parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    top = commands_parser.add_parser("style", parents=[common], help="the user's way of working: rules and gates for briefs")
    actions = top.add_subparsers(dest="style_command", required=True)
    add = actions.add_parser("add", parents=[common], help="store one rule (one short sentence)")
    add.add_argument("--id", required=True)
    add_text_source(add, "text", "the rule, in English (it goes into briefs)", True)
    add.add_argument("--text-user", help="the user's own words, shown in style list only")
    add.add_argument("--text-user-file", help="file holding the user's own words")
    add_text_source(add, "good", "an example of doing it right", False)
    add_text_source(add, "bad", "an example of doing it wrong", False)
    add.add_argument("--kinds", help="task kinds it applies to, comma separated (default: all)")
    add.add_argument("--projects", help="owner/repo, comma separated (default: all)")
    add.add_argument("--roles", help="lead, worker (default: both)")
    add.add_argument("--replace", action="store_true", help="replace the rule with this id")
    add.add_argument("--yes", action="store_true", help="add although a similar rule exists")
    add.set_defaults(handler=cmd_add)
    listing = actions.add_parser("list", parents=[common], help="rules and gates in force here")
    listing.add_argument("--kind", help="only what a brief of this task kind gets")
    listing.add_argument("--role", choices=style.ROLES, default="worker", help="reader for --kind")
    listing.set_defaults(handler=cmd_list)
    remove = actions.add_parser("remove", parents=[common], help="remove one rule by id")
    remove.add_argument("--id", required=True)
    remove.set_defaults(handler=cmd_remove)
    gate = actions.add_parser("gate", parents=[common], help="set what one action needs")
    gate.add_argument("action", help="e.g. commit, server_deploy, store_release")
    gate.add_argument("level", choices=style.GATE_LEVELS)
    gate.set_defaults(handler=cmd_gate)
    imported = actions.add_parser("import", parents=[common], help="preview a style file (.json or .md), --yes writes it")
    imported.add_argument("--file", required=True)
    imported.add_argument("--yes", action="store_true")
    imported.set_defaults(handler=cmd_import)
