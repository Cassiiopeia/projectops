"""Init command of orchestra_cli: start a run and make it current; a caller that names itself (--session or --agent-id) is the lead
Without a name nothing is registered (lead take can still do it later)
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Optional, Union

from . import accounts, run_lookup, caller_identity, config, project, roster, runtimes, seat, session_transcript, store, strings, watcher
from .defaults import LEAD_ROLE_NAME
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser, REFUSAL_NEXT_STEPS, text_params

# Name a person says for a run over several repositories
PORTFOLIO_NAME = "all-projects"
# Where the lead's transcript path came from
TRANSCRIPT_GIVEN = "given"
TRANSCRIPT_DERIVED = "derived"


def cmd_init(args) -> dict:
    """New run folder > the lead registered when named > it becomes the current run"""
    texts = strings.Strings(strings.language(args.lang))
    project_info = project.detect(Path.cwd())
    if args.repo is not None:
        repo_info = _repo_project(args.repo)
        if isinstance(repo_info, Refusal):
            return _refusal_answer(texts, project_info.key, repo_info)
        project_info = repo_info
    refusal = _identity_refusal(args)
    if refusal:
        return _refusal_answer(texts, project_info.key, refusal)
    limit = accounts.resolve_names(_names_of(args.accounts)) if args.accounts is not None else []
    if isinstance(limit, Refusal):
        return _refusal_answer(texts, project_info.key, limit)
    listed = _listed_projects(args)
    if isinstance(listed, Refusal):
        return _refusal_answer(texts, project_info.key, listed)
    with run_lookup.names_lock():
        open_here = [record for record in run_lookup.open_runs(run_lookup.runs_of(project_info.key))]
        # A portfolio run sits next to project runs: only a run of the same kind needs --new
        same_kind = [record for record in open_here if record.is_portfolio == bool(listed)]
        if same_kind and not args.is_new:
            names = ", ".join(f"{record.label} ({record.goal or '-'})" for record in same_kind)
            return {"ok": False, "code": "run_already_open", "project": project_info.key,
                    "runs": [{"name": record.name, "run_id": record.run_id, "goal": record.goal} for record in same_kind],
                    "summary": texts.text("lookup.already_open", project=project_info.key, runs=names),
                    "next": "take it over (lead take --run <name>), close it, or start another with init --new"}
        name = run_lookup.free_name(PORTFOLIO_NAME if listed else project_info.root.name)
        previous_run_id = _previous_run_id(project_info.key)
        run_id = store.create_run(project_info.key, args.goal, project_info.root, name)
        if listed:
            _mark_portfolio(store.run_dir(project_info.key, run_id), listed)
        if limit:
            accounts.save(store.run_dir(project_info.key, run_id), limit)
    answer = {"ok": True, "code": "ok", "project": project_info.key, "run_id": run_id, "name": name, "lead_role": LEAD_ROLE_NAME,
              "goal": args.goal, "next": "orchestra_cli.py status"}
    if listed:
        answer["projects"] = sorted(listed)
    lines = [texts.text("init.started", run_id=f"{name} ({run_id})", project=project_info.key)]
    if args.goal:
        lines.append(texts.text("init.goal", goal=args.goal))
    if limit:
        answer["accounts"] = limit
        lines.append(texts.text("accounts.set", accounts=", ".join(limit)))
    warnings = []
    if _is_lead_named(args):
        registered = _register_lead(texts, store.run_dir(project_info.key, run_id), args)
        if isinstance(registered, Refusal):
            return _refusal_answer(texts, project_info.key, registered)
        lead, transcript, transcript_source, lead_warnings = registered
        answer.update({"lead": lead.to_dict(), "term": seat.term_of(seat.holder_entry(store.run_dir(project_info.key, run_id))), "transcript": transcript,
                       "transcript_source": transcript_source})
        lines.append(texts.text("init.lead_registered", agent_id=lead.agent_id, runtime=lead.runtime or "?",
                                profile=lead.profile or "?", session_id=lead.session_id or "-"))
        warnings += lead_warnings
    elif args.runtime or args.profile or args.transcript:
        warnings.append(texts.text("init.identity_missing"))
    # The pointer moves last: a refused lead leaves the previous current run untouched
    # current.json is for older code: it keeps naming the first open run until that one closes
    if not any(record.run_id == previous_run_id for record in open_here):
        store.set_current(project_info.key, run_id)
    if watcher.ensure_started(store.run_dir(project_info.key, run_id), config.load(project_info)):
        lines.append(texts.text("init.watcher_started"))
    warnings += watcher.readiness_problems(store.run_dir(project_info.key, run_id), config.load(project_info))
    work_style = config.load(project_info).style
    if not work_style.rules and not work_style.shared_rules:
        lines.append(texts.text("init.no_style_rules"))
    if previous_run_id:
        answer["previous_run_id"] = previous_run_id
        warnings.append(texts.text("init.previous_run_open", run_id=previous_run_id))
    if warnings:
        answer["warnings"] = warnings
    answer["summary"] = "\n".join(lines)
    return answer


def cmd_accounts(args) -> dict:
    """Show, set or remove the accounts this run may use"""
    def execute(context: RunContext) -> dict:
        if args.set is not None:
            names = accounts.resolve_names(_names_of(args.set))
            if isinstance(names, Refusal):
                return refusal_answer(context, names)
            accounts.save(context.run, names)
        elif args.is_cleared:
            accounts.save(context.run, [])
        names = accounts.of_run(context.run)
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, "accounts": names,
                "summary": context.texts.text("accounts.set" if names else "accounts.none", accounts=", ".join(names)),
                "next": None}

    return in_run(args, execute)


def _listed_projects(args) -> Union[dict, Refusal]:
    """--portfolio a,b > {project key: {root}}; empty for a project run"""
    if args.portfolio is None:
        return {}
    listed = {}
    for folder in _names_of(args.portfolio):
        info = _repo_project(folder)
        if isinstance(info, Refusal):
            return info
        listed[info.key] = {store.ROOT_KEY: str(info.root)}
    return listed or Refusal("repo_not_git", {"repo": args.portfolio})


def _mark_portfolio(run: Path, listed: dict) -> None:
    meta = store.read_json(run / store.RUN_FILE_NAME, {})
    meta.update({run_lookup.PORTFOLIO_KEY: True, run_lookup.PROJECTS_KEY: listed})
    store.write_json(run / store.RUN_FILE_NAME, meta)


def _repo_project(repo: str) -> Union[project.ProjectInfo, Refusal]:
    """The project of --repo: a folder inside a git repository (its root and key), else repo_not_git"""
    try:
        folder = Path(repo).expanduser().resolve()
    except (OSError, RuntimeError):
        return Refusal("repo_not_git", {"repo": repo})
    if not folder.is_dir() or not project.is_inside_repo(folder):
        return Refusal("repo_not_git", {"repo": str(folder)})
    return project.detect(folder)


def _names_of(text: str) -> list:
    return [name.strip() for name in text.split(",") if name.strip()]


def _previous_run_id(project_key: str) -> Optional[str]:
    """The run that is current now; an unreadable pointer counts as none (init replaces it, as it always did)"""
    try:
        return store.current_run_id(project_key)
    except store.StoreError:
        return None


def _is_lead_named(args) -> bool:
    return args.agent_id is not None or args.session_id is not None


def _identity_refusal(args) -> Optional[Refusal]:
    """Blank names are refused before the run folder exists"""
    if args.agent_id is not None and not args.agent_id.strip():
        return Refusal("bad_agent_id")
    if args.session_id is not None and not args.session_id.strip():
        return Refusal("bad_session")
    return None


def _register_lead(texts: strings.Strings, run: Path, args):
    """Lead role for the named agent (its session bound), then its transcript: given, else found by session id
    Returns (agent, transcript path or None, its source, warnings), or the refusal
    """
    # The runtime's own id reaches the lead through that runtime's messages; a session id only names the session
    agent_id = args.agent_id or caller_identity.environment_runtime_agent_id() or args.session_id
    runtime = args.runtime or caller_identity.environment_runtime()
    lead = roster.set_role(run, LEAD_ROLE_NAME, agent_id, runtime, args.profile, args.session_id)
    if isinstance(lead, Refusal):
        return lead
    transcript, source = _transcript_of(args)
    warnings = []
    # Without a bound session the lineage hook never sees the lead
    if args.session_id is None:
        warnings.append(texts.text("init.hook_blind", agent_id=agent_id))
    if transcript:
        recorded = roster.set_transcript(run, agent_id, transcript)
        lead = lead if isinstance(recorded, Refusal) else recorded
    elif args.session_id:
        warnings.append(texts.text("init.transcript_not_found", session_id=args.session_id))
    return lead, transcript, source, warnings


def _transcript_of(args) -> tuple:
    """(path, source): --transcript as an absolute path, else the Claude Code file of the session (only a file that exists)"""
    if args.transcript:
        return os.path.abspath(os.path.expanduser(args.transcript)), TRANSCRIPT_GIVEN
    found = session_transcript.find_transcript(args.session_id, args.profile) if args.session_id else None
    return (found, TRANSCRIPT_DERIVED) if found else (None, None)


def _refusal_answer(texts: strings.Strings, project_key: str, refusal: Refusal) -> dict:
    return {"ok": False, "code": refusal.code, "project": project_key, "details": refusal.details,
            "summary": texts.text(f"refusal.{refusal.code}", **text_params(refusal.details)),
            "next": REFUSAL_NEXT_STEPS.get(refusal.code)}


def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add init to the CLI parser (common holds --lang and --brief)"""
    init = commands_parser.add_parser("init", parents=[common], help="start a run in this project (current run); name yourself to be its lead")
    init.add_argument("--new", dest="is_new", action="store_true", help="start a second run although one is open for this project")
    init.add_argument("--accounts", help="comma separated usage-guard aliases (and machine names): the only accounts this run may use")
    init.add_argument("--goal", help="what this run should achieve (kept in run.json)")
    init.add_argument("--session", dest="session_id", help="your session id: you become the lead and the session is bound to you")
    init.add_argument("--agent-id", help=f"your agent id (default: {caller_identity.agent_id_env_text()})")
    init.add_argument("--runtime", help=f"runtime that runs you ({', '.join(runtimes.names())}; default: from the environment)")
    init.add_argument("--profile", help="account profile alias you run on")
    init.add_argument("--transcript", help="your transcript file (default: the Claude Code transcript of --session, when found)")
    init.add_argument("--repo", help="git repository the run works in, when you run from another folder (default: this folder's repo)")
    init.add_argument("--portfolio", metavar="REPOS", help="comma separated repository folders: one run over several projects")
    init.set_defaults(handler=cmd_init)

    limit = commands_parser.add_parser("accounts", parents=[common, run_option_parser()],
                                       help="the accounts this run may use (only the user decides them)")
    change = limit.add_mutually_exclusive_group()
    change.add_argument("--set", help="comma separated usage-guard aliases")
    change.add_argument("--clear", dest="is_cleared", action="store_true", help="remove the run's own limit")
    limit.set_defaults(handler=cmd_accounts, lead_only=seat.always)
