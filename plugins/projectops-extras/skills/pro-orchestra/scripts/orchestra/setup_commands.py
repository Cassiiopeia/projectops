"""Setup command of orchestra_cli: detect runtimes and profiles, ask only what detection cannot settle, write the answers
Nothing is written without --yes: --apply --yes writes the user layer (config.json), --project --yes the project layer (version.yml)
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from . import config, plugin_coverage, project, setup_answers, setup_flow, strings
from .refusal import Refusal
from .run_context import REFUSAL_NEXT_STEPS, text_params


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
    detection = setup_flow.detect(effective)
    plan = _Plan(info, detection, setup_flow.open_questions(texts, detection, effective, answers), answers,
                 setup_answers.user_patch(answers), setup_flow.recommended_project_layer(effective, answers),
                 not setup_flow.has_project_layer(effective), is_writing_user, is_writing_project,
                 {"user": False, "project": False})
    _write_layers(plan)
    payload = {"ok": True, "code": "ok", "project": info.key, "is_applied": plan.is_writing, "written": plan.written,
               "detected": _detected(detection), "questions": plan.questions, "answers": answers,
               "user_layer_patch": plan.user_patch, "project_layer_missing": plan.is_project_layer_missing,
               "project_layer_writable": info.version_yml is not None, "recommended_project": plan.recommended_project,
               "config_path": str(config.config_path()), "summary": _summary(texts, plan),
               "next": _next_step(plan), "warnings": _warnings(texts, plan, effective)}
    if not payload["warnings"]:
        del payload["warnings"]
    return payload


def _write_layers(plan: _Plan) -> None:
    """User layer when answers gave something to write; project layer only while version.yml has no orchestra block"""
    if plan.is_writing_user and plan.user_patch:
        config.save_user(plan.user_patch)
        plan.written["user"] = True
    if plan.is_writing_project and plan.is_project_layer_missing:
        config.save_project(plan.info, plan.recommended_project)
        plan.written["project"] = True


def _detected(detection: setup_flow.Detection) -> dict:
    return {"runtimes": detection.runtime_names,
            "profiles": [{"alias": profile.profile_alias, "provider": profile.provider, "status": profile.status}
                         for profile in detection.profiles],
            "usage_guard_problem": detection.usage_problem, "claude_plugin_coverage": detection.plugin_rows}


def _warnings(texts: strings.Strings, plan: _Plan, effective: config.Effective) -> list:
    detection = plan.detection
    warnings = []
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
                        profile_count=len(detection.profiles), question_count=len(plan.questions))]
    unknown_folders = [row["folder"] for row in detection.plugin_rows if row["state"] == plugin_coverage.STATE_UNKNOWN]
    if unknown_folders:
        lines.append(texts.text("setup.plugin_unknown", folders=", ".join(unknown_folders)))
    if plan.is_writing_user:
        lines.append(texts.text("setup.applied_user", config_path=config.config_path()) if plan.written["user"]
                     else texts.text("setup.nothing_to_write"))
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
    setup.set_defaults(handler=cmd_setup)
