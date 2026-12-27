"""Setup command of orchestra_cli: detect runtimes and profiles, ask only what detection cannot settle, write the answers
Nothing is written without --yes: --apply --yes writes the user layer (config.json), --project --yes the project layer (version.yml)
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import config, config_backup, first_run, model_seats, plugin_coverage, project, setup_answers, setup_flow, store, strings, watcher
from .refusal import Refusal
from .run_context import REFUSAL_NEXT_STEPS, text_params

# What a failed write can raise: refused settings, an unwritable or unreadable file, a lock another session holds
WRITE_ERRORS = (config.ConfigError, OSError, store.StoreError, store.LockTimeoutError)
# Longest reason text in an answer
REASON_MAX_CHARACTERS = 300


@dataclass
class _Plan:
    """What one setup call found and decided; written says which layers this call wrote"""
    info: project.ProjectInfo
    detection: setup_flow.Detection
    questions: list
    answers: dict
    user_patch: dict
    recommended_project: dict
    is_project_layer_missing: bool
    is_writing_user: bool
    is_writing_project: bool
    written: dict
    # Copy of config.json made before the user layer was rewritten (None: no earlier file, or nothing changed)
    backup_path: Optional[str] = None

    @property
    def is_writing(self) -> bool:
        return self.is_writing_user or self.is_writing_project


def cmd_setup(args) -> dict:
    """Plan: detection > open questions > what each layer would get; with --apply --yes the user layer is written"""
    texts = strings.Strings(strings.language(args.lang))
    info = project.detect(Path.cwd())
    effective = config.load(info)
    answers = setup_answers.parse(args.answers)
    if isinstance(answers, Refusal):
        return _refusal_answer(texts, info.key, answers)
    is_writing_user = args.is_apply and args.is_confirmed
    is_writing_project = args.should_write_project and args.is_confirmed
    # Refused before anything is written, so a refused call leaves both layers as they were
    if is_writing_project and info.version_yml is None:
        return _refusal_answer(texts, info.key, Refusal("no_version_yml", {"root": info.root}))
    if args.is_declined:
        return _decline_answer(texts, info.key)
    detection = setup_flow.detect(effective)
    if args.is_recommended:
        recommended = setup_answers.parse(first_run.recommended_answers(texts, detection, effective, answers))
        # An answer the user gave wins over the recommended one
        answers = {**recommended, **answers}
    plan = _Plan(info, detection, setup_flow.open_questions(texts, detection, effective, answers), answers,
                 setup_answers.user_patch(answers), setup_flow.recommended_project_layer(effective, answers),
                 not setup_flow.has_project_layer(effective), is_writing_user, is_writing_project,
                 {"user": False, "project": False})
    try:
        _write_layers(plan)
    except WRITE_ERRORS as error:
        # Nothing saved yet: the usual error answer. The user layer saved and the project layer failed: say what is saved
        if not plan.written["user"]:
            raise
        return _project_write_failed_answer(texts, plan, error)
    payload = {"ok": True, "code": "ok", "project": info.key, "is_applied": plan.is_writing, "written": plan.written,
               "config_backup": plan.backup_path, "detected": _detected(detection), "questions": plan.questions, "answers": answers,
               "user_layer_patch": plan.user_patch, "project_layer_missing": plan.is_project_layer_missing,
               "project_layer_writable": info.version_yml is not None, "recommended_project": plan.recommended_project,
               "config_path": str(config.config_path()), "summary": _summary(texts, plan),
               "next": _next_step(plan), "warnings": _warnings(texts, plan, effective)}
    # Read after the write, so a limit saved by this call is shown
    seat_rows = model_seats.rows(config.load(info))
    if seat_rows:
        payload["model_seats"] = seat_rows
        payload["summary"] = "\n".join([payload["summary"], *model_seats.lines(texts, seat_rows)])
    payload["warnings"] += model_seats.over_server_slots(texts, config.load(info))
    if not payload["warnings"]:
        del payload["warnings"]
    if args.is_recommended and plan.written["user"]:
        first_run.accept()
        payload["summary"] = "\n".join([texts.text("first_use.saved"), payload["summary"]])
    elif not (answers or plan.is_writing or args.is_recommended or args.is_apply or args.should_write_project):
        first_run.attach(payload, detection)
    return payload


def _decline_answer(texts: strings.Strings, project_key: str) -> dict:
    if first_run.decline():
        return {"ok": True, "code": "declined", "project": project_key, "summary": texts.text("first_use.declined")}
    return {"ok": False, "code": "config_unreadable", "project": project_key, "summary": texts.text("first_use.unreadable"),
            "next": "fix config.json by hand; it is never overwritten while it cannot be read"}


def _write_layers(plan: _Plan) -> None:
    """User layer when answers gave something to write; project layer only while version.yml has no orchestra block"""
    if plan.is_writing_user and plan.user_patch:
        known_backups = set(config_backup.backup_files(config.config_path()))
        config.save_user(plan.user_patch)
        plan.written["user"] = True
        new_backups = [path for path in config_backup.backup_files(config.config_path()) if path not in known_backups]
        plan.backup_path = str(new_backups[-1]) if new_backups else None
    if plan.is_writing_project and plan.is_project_layer_missing:
        config.save_project(plan.info, plan.recommended_project)
        plan.written["project"] = True


def _project_write_failed_answer(texts: strings.Strings, plan: _Plan, error: Exception) -> dict:
    """The user layer is saved, the project layer is not: the answer says so and how to write version.yml again"""
    code = error.code if isinstance(error, config.ConfigError) else "project_layer_failed"
    reason = str(error)[:REASON_MAX_CHARACTERS] or type(error).__name__
    return {"ok": False, "code": code, "project": plan.info.key, "is_applied": True, "written": plan.written,
            "config_backup": plan.backup_path, "user_layer_patch": plan.user_patch,
            "summary": texts.text("setup.project_write_failed", config_path=config.config_path(),
                                  version_yml_path=plan.info.version_yml, reason=reason),
            "next": "your own settings are saved; fix version.yml, then orchestra_cli.py setup --project --yes writes the project layer"}


def _detected(detection: setup_flow.Detection) -> dict:
    return {"runtimes": detection.runtime_names,
            "profiles": [{"alias": profile.profile_alias, "provider": profile.provider, "status": profile.status}
                         for profile in detection.profiles],
            "usage_guard_problem": detection.usage_problem, "claude_plugin_coverage": detection.plugin_rows,
            "agent_folders": detection.agent_folders, "unlimited_suggestions": detection.unlimited_suggestions}


def _warnings(texts: strings.Strings, plan: _Plan, effective: config.Effective) -> list:
    detection = plan.detection
    warnings = []
    warnings += watcher.readiness_problems(None, effective)
    if not detection.runtime_names:
        warnings.append(texts.text("setup.no_runtime"))
    chosen = plan.answers.get(setup_answers.ANSWER_RUNTIME)
    if chosen and chosen not in detection.runtime_names:
        warnings.append(texts.text("setup.runtime_not_detected", runtime=chosen))
    if detection.usage_problem:
        warnings.append(texts.text("setup.usage_unavailable", code=detection.usage_problem))
    elif not detection.profiles:
        warnings.append(texts.text("setup.no_profile"))
    for folder in plugin_coverage.folders_without_coverage(detection.plugin_rows):
        warnings.append(texts.text("setup.plugin_not_active", folder=folder))
    if effective.project_alias_keys:
        warnings.append(texts.text("effective.alias_in_project", keys=", ".join(effective.project_alias_keys)))
    if plan.is_writing_user and plan.questions:
        warnings.append(texts.text("setup.unanswered", ids=", ".join(question["id"] for question in plan.questions)))
    if plan.is_writing_project and not plan.is_project_layer_missing:
        warnings.append(texts.text("setup.project_layer_exists"))
    return warnings


def _summary(texts: strings.Strings, plan: _Plan) -> str:
    detection = plan.detection
    lines = [texts.text("setup.summary", project=plan.info.key, runtimes=", ".join(detection.runtime_names) or "-",
                        profile_count=detection.usable_profile_count, question_count=len(plan.questions))]
    unknown_folders = [row["folder"] for row in detection.plugin_rows if row["state"] == plugin_coverage.STATE_UNKNOWN]
    if unknown_folders:
        lines.append(texts.text("setup.plugin_unknown", folders=", ".join(unknown_folders)))
    if plan.is_writing_user:
        lines.append(texts.text("setup.applied_user", config_path=config.config_path()) if plan.written["user"]
                     else texts.text("setup.nothing_to_write"))
        if plan.backup_path:
            lines.append(texts.text("setup.backup_made", backup_path=plan.backup_path))
    elif plan.user_patch:
        lines.append(texts.text("setup.would_write_user", patch=json.dumps(plan.user_patch, ensure_ascii=False)))
    if plan.written["project"]:
        lines.append(texts.text("setup.applied_project", version_yml_path=plan.info.version_yml))
    elif plan.is_project_layer_missing and not plan.is_writing_project:
        lines.append(texts.text("setup.project_layer_missing",
                                recommended=json.dumps(plan.recommended_project, ensure_ascii=False)))
    return "\n".join(lines)


def _next_step(plan: _Plan) -> str:
    if plan.is_writing:
        return 'orchestra_cli.py effective shows every setting with its source; orchestra_cli.py init --goal "<goal>" starts a run'
    if plan.questions:
        first = plan.questions[0]
        recommended = f" (recommended: {first['recommended']})" if first["recommended"] else ""
        return (f"ask the user {first['id']}{recommended}, then run setup again with every answer so far as --answer id=value; "
                "when nothing is left to ask, add --apply --yes")
    project_step = ("; orchestra_cli.py setup --project --yes writes the recommended project layer to version.yml"
                    if plan.is_project_layer_missing and plan.info.version_yml is not None else "")
    return f"orchestra_cli.py setup --apply --yes [--answer id=value ...] writes your settings{project_step}"


def _refusal_answer(texts: strings.Strings, project_key: str, refusal: Refusal) -> dict:
    return {"ok": False, "code": refusal.code, "project": project_key, "details": refusal.details,
            "summary": texts.text(f"refusal.{refusal.code}", **text_params(refusal.details)),
            "next": REFUSAL_NEXT_STEPS.get(refusal.code)}


def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add setup to the CLI parser (common holds --lang and --brief)"""
    setup = commands_parser.add_parser("setup", parents=[common],
                                       help="first run: detect runtimes and profiles, ask only what is open, write the settings")
    setup.add_argument("--answer", dest="answers", action="append", metavar="ID=VALUE",
                       help="an answer to a question (ids are config keys: " + ", ".join(setup_answers.KNOWN_ANSWER_IDS) + ")")
    setup.add_argument("--apply", dest="is_apply", action="store_true", help="write the answers to config.json (needs --yes)")
    setup.add_argument("--project", dest="should_write_project", action="store_true",
                       help="write the recommended lead policy to version.yml (needs --yes; only while it has no orchestra block)")
    setup.add_argument("--yes", dest="is_confirmed", action="store_true", help="confirm the writes; without it setup only plans")
    setup.add_argument("--recommended", dest="is_recommended", action="store_true",
                       help="take the recommended answer for every open question that has a safe one (--answer wins)")
    setup.add_argument("--decline", dest="is_declined", action="store_true", help="save nothing and do not offer the setup again")
    setup.set_defaults(handler=cmd_setup)
