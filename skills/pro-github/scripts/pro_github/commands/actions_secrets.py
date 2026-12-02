"""Actions Secret subcommand: secrets (list|set|check)."""
from __future__ import annotations

import os
from pathlib import Path

from common.emit import emit
from common.gh_client import GitHubAPIError, PyNaClMissingError
from pro_github.registry import Command
from pro_github.responses import api_error, missing_pat
from pro_github.store_readiness import build_readiness_report


def cmd_secrets(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    try:
        if args.sub == "check":
            return _check_readiness(args, api, pat)
        if args.sub == "list":
            secrets = api.list_secrets(args.owner, args.repo, pat)
            return emit({
                "count": len(secrets),
                "secrets": secrets,
                "summary": f"{args.owner}/{args.repo}: {len(secrets)} secret(s)",
            })
        if args.sub == "set":
            if not args.name:
                return emit({"ok": False, "code": "missing_argument", "error": "name is required"})
            value = os.environ.get("SECRET_VALUE")
            if args.value_file:
                # Multi-line values (a whole .env, etc.) come from a file: read as is with no shell escaping
                try:
                    value = Path(args.value_file).read_text(encoding="utf-8")
                except OSError as error:
                    return emit({"ok": False, "code": "value_file_not_found", "error": f"{args.value_file}: {error}"})
            if value is None:
                return emit({
                    "ok": False, "code": "missing_secret_value",
                    "error": "put the value in the SECRET_VALUE environment variable or pass a file with --value-file.",
                })
            result = api.set_secret(args.owner, args.repo, args.name, value, pat)
            return emit({**result, "summary": f"updated secret {args.name}"})
        return emit({"ok": False, "code": "unknown_subcommand", "error": f"unknown: {args.sub}"})
    except PyNaClMissingError as e:
        return emit({"ok": False, "code": e.code, "error": str(e), "hint": "pip install PyNaCl"})
    except GitHubAPIError as e:
        return api_error(e)


def _names_or_none(lookup, args, pat) -> list[str] | None:
    """Optional name source (organization secrets, variables): None when GitHub refuses it"""
    try:
        return lookup(args.owner, args.repo, pat)
    except GitHubAPIError:
        return None


def _readiness_summary(args, report: dict) -> str:
    target = f"{args.owner}/{args.repo}"
    if report["verdict"] == "no_workflows":
        return f"{target}: no installed workflow uses secrets or guarded files"
    if report["verdict"] == "ready":
        return f"{target}: {len(report['workflows'])} workflow(s) have what they need"
    not_ready = [workflow for workflow in report["workflows"] if workflow["status"] == "missing"]
    wizard_labels = ", ".join(wizard["label"] for wizard in report["wizards"])
    return (f"{target}: {len(not_ready)} of {len(report['workflows'])} workflow(s) are missing secrets or files"
            + (f"; wizards to run: {wizard_labels}" if wizard_labels else ""))


def _check_readiness(args, api, pat) -> int:
    """Installed workflows' secrets and files <-> registered names: read-only, values never requested"""
    project_root = Path(args.project_root or os.getcwd()).resolve()
    if not project_root.is_dir():
        return emit({"ok": False, "code": "not_found", "error": f"--project-root does not exist: {project_root}"})
    repository_names = api.list_secret_names(args.owner, args.repo, pat)
    organization_names = _names_or_none(api.list_organization_secret_names, args, pat)
    variable_names = _names_or_none(api.list_variable_names, args, pat)
    available = set(repository_names) | set(organization_names or [])
    report = build_readiness_report(project_root, available, set(variable_names or []))
    return emit({
        **report,
        "project_root": str(project_root),
        # Counts only: None = GitHub refused that list (personal repo or missing access), so it was not counted
        "registered": {"repository_secrets": len(repository_names),
                       "organization_secrets": None if organization_names is None else len(organization_names),
                       "variables": None if variable_names is None else len(variable_names)},
        "summary": _readiness_summary(args, report),
        "next": None if report["verdict"] != "missing" else
                ("agent: per wizards[], tell the user which wizard page or guide to open and what it produces; "
                 "register its secrets with `secrets set` (value via SECRET_VALUE or --value-file, never in chat), "
                 "commit missing_files, then run secrets check again"),
    })


# ── Arguments ──

def _configure_secrets(parser) -> None:
    parser.add_argument("sub", choices=["list", "set", "check"])
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("name", nargs="?")
    parser.add_argument("--value-file", dest="value_file", default=None,
                        help="set: file holding the value (instead of SECRET_VALUE; may span lines)")
    parser.add_argument("--project-root", dest="project_root", default=None,
                        help="check: local checkout whose installed workflows are read (default: current folder)")


COMMANDS = [
    Command(name="secrets", help="manage Actions secrets (list|set|check: store and deploy readiness)", run=cmd_secrets,
            configure=_configure_secrets),
]
