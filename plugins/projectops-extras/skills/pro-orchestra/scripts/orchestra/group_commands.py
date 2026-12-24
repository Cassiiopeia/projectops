"""Task options that place work on machines (add --machine, --on, --commit, --check, --branch) and the compare command"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Union

from . import git_source, groups, issue_proof, ledger, machines, project
from .refusal import Refusal
from .run_context import RunContext, in_run, refusal_answer, run_option_parser
from .text_input import text_or_file

DEFAULT_REVISION = "HEAD"
WHOLE_REPO_SCOPE = ["."]
CHECK_NAME_MAX_CHARACTERS = 80
# State of a group > what the lead does next
NEXT_BY_STATE = {
    groups.STATE_PASSED: "every platform passed on this commit: the work that depends on {group} may go on",
    groups.STATE_FAILED: "find the cause of each failed row in the code first (failed_everywhere: look in shared code; failed_on_some: look in that "
                         "platform's code, then ask whether the others hide the same fault), then show the user the table and the confirmed problems",
    groups.STATE_INCOMPLETE: "do not call it passed: say which machine, platform or check has no result, then dispatch it again or connect the machine",
    groups.STATE_NOT_COMPARABLE: "the machines tested different commits: add a new group on one commit",
}


# add: where the work runs

def add_work_options(add: argparse.ArgumentParser) -> None:
    place = add.add_mutually_exclusive_group()
    place.add_argument("--machine", help="saved machine that does the task (default: this computer)")
    place.add_argument("--on", help="the same check on several machines, comma separated (mac,here), or all")
    add.add_argument("--commit", help="commit the workers of --machine or --on use (default: HEAD); it must be on the remote")
    add.add_argument("--check", action="append", metavar="NAME=COMMAND",
                     help="check every machine runs and answers under this name (repeat for several; the command may be empty)")
    add.add_argument("--repo", help="folder of the repository the task works in (default: the run's project); its rules go into the brief")
    add.add_argument("--branch", help="with --machine: the worker may change code and push it to this branch")
    add.add_argument("--order-file", help="file with the full order, when the title is not enough")
    add.add_argument("--minutes", type=float, help="running minutes before the lead is asked (default: minutes.<kind>, else none)")
    add.add_argument("--issue", action="append",
                     help="GitHub issue of the task (URL, owner/repo#12 or 12; repeat for several): verify then needs the proof on each")


def add_tasks(context: RunContext, args) -> Union[ledger.Task, list, Refusal]:
    """One task, or with --on one task per machine as a group"""
    order = text_or_file(None, args.order_file)
    if isinstance(order, Refusal):
        return order
    kinds = context.effective.get("kinds", {})
    issues = issue_proof.references_of(args.issue, Path(args.repo).expanduser() if args.repo else repo_folder(context))
    if isinstance(issues, Refusal):
        return issues
    issue, more_issues = (issues[0], issues[1:] or None) if issues else (None, None)
    minutes = args.minutes if args.minutes is not None else (context.effective.get("minutes") or {}).get(args.kind)
    if minutes is not None and not (isinstance(minutes, (int, float)) and minutes > 0):
        return Refusal("bad_minutes")
    machine_name = None if args.machine == machines.HERE else args.machine
    if not machine_name and not args.on:
        stray = [flag for flag, value in (("--commit", args.commit), ("--check", args.check), ("--branch", args.branch)) if value]
        if stray:
            return Refusal("needs_machine", {"flags": stray})
        repo = git_source.repository_of(Path(args.repo).expanduser()) if args.repo else None
        if isinstance(repo, Refusal):
            return repo
        return ledger.add(context.run, args.title, args.kind, args.scope or [], args.depends_on or [], valid_kinds=kinds,
                          work={key: value for key, value in (("repo", str(repo) if repo else None), ("order", order),
                                                              ("issue", issue), ("more_issues", more_issues),
                                                              ("minutes", minutes)) if value})
    work = _work_of(context, args, order)
    if isinstance(work, Refusal):
        return work
    if issue:
        work["issue"] = issue
    if more_issues:
        work["more_issues"] = more_issues
    if minutes:
        work["minutes"] = minutes
    if args.on:
        return _add_group(context, args, work, kinds)
    if machines.find(machine_name) is None:
        return machines.unknown_refusal(machine_name)
    # A worker that changes nothing needs no scope of its own
    scope = args.scope or ([] if args.branch else WHOLE_REPO_SCOPE)
    return ledger.add(context.run, args.title, args.kind, scope, args.depends_on or [], valid_kinds=kinds,
                      work={**work, "machine": machine_name})


def _work_of(context: RunContext, args, order) -> Union[dict, Refusal]:
    """What a reply worker needs besides the order: one pushed commit, the checks, the branch it may push"""
    folder = git_source.repository_of(Path(args.repo).expanduser() if args.repo else repo_folder(context))
    if isinstance(folder, Refusal):
        return folder
    commit = git_source.pushed_commit(folder, args.commit or DEFAULT_REVISION)
    if isinstance(commit, Refusal):
        return commit
    checks = _checks_of(args.check or [])
    if isinstance(checks, Refusal):
        return checks
    if args.branch:
        refusal = Refusal("branch_in_group") if args.on else git_source.branch_refusal(folder, args.branch)
        if refusal:
            return refusal
    work = {"repo": str(folder) if args.repo else None, "commit": commit, "checks": checks, "branch": args.branch, "order": order}
    return {key: value for key, value in work.items() if value}


def task_repository(context: RunContext, task: dict) -> tuple:
    """(folder, project key) of the repository a machine task works in: its --repo, else the run's project"""
    if not task.get("repo"):
        return context.project_info.root, context.project_info.key
    return Path(task["repo"]), project.detect(Path(task["repo"])).key


def repo_folder(context: RunContext) -> Path:
    """The folder the lead stands in while it belongs to this project (its worktree has its own HEAD), else the project root"""
    return Path.cwd() if project.detect(Path.cwd()).key == context.project_info.key else context.project_info.root


def _checks_of(entries: list) -> Union[list, Refusal]:
    checks = []
    for entry in entries:
        name, _, command = entry.partition("=")
        name = " ".join(name.split())
        if not name or len(name) > CHECK_NAME_MAX_CHARACTERS or any(check["name"] == name for check in checks):
            return Refusal("bad_check", {"check": entry[:CHECK_NAME_MAX_CHARACTERS]})
        checks.append({"name": name, "command": command.strip()})
    return checks


def _add_group(context: RunContext, args, work: dict, kinds: dict) -> Union[list, Refusal]:
    saved = machines.saved()
    wanted = [name.strip() for name in args.on.split(",") if name.strip()]
    names = [*saved, machines.HERE] if wanted == [machines.ALL] else list(dict.fromkeys(wanted))
    unknown = next((name for name in names if name != machines.HERE and name not in saved), None)
    if unknown is not None:
        return machines.unknown_refusal(unknown)
    if not names:
        return machines.unknown_refusal(args.on)
    if not work.get("checks"):
        return Refusal("no_checks")
    covered = {machines.this_os() if name == machines.HERE else saved[name].os for name in names}
    required = _required_platforms(context)
    if isinstance(required, Refusal):
        return required
    return ledger.add_group(context.run, args.title, args.kind, args.scope or WHOLE_REPO_SCOPE, args.depends_on or [], valid_kinds=kinds,
                            work=work, machine_names=[None if name == machines.HERE else name for name in names],
                            missing_platforms=[platform for platform in required if platform not in covered])


def _required_platforms(context: RunContext) -> Union[list, Refusal]:
    """platforms of version.yml (or the personal layer): every group has to cover them"""
    platforms = context.effective.get("platforms") or []
    if not isinstance(platforms, list) or any(platform not in machines.OS_NAMES for platform in platforms):
        return Refusal("bad_platforms", {"platforms": list(machines.OS_NAMES)})
    return platforms


# compare

def cmd_compare(args) -> dict:
    """Every check per machine, what the pattern suggests, and whether the group passed"""
    def execute(context: RunContext) -> dict:
        tasks = ledger.list_tasks(context.run)
        compared = groups.compare(tasks, args.group)
        if compared is None:
            known = sorted({groups.group_id_of(task) for task in tasks if groups.group_id_of(task)})
            return refusal_answer(context, Refusal("unknown_group", {"group": args.group, "groups": known}))
        state = compared["state"]
        return {"ok": True, "code": "ok", "project": context.project_info.key, "run_id": context.run_id, **compared,
                "table_markdown": _table(compared), "summary": _summary(context, compared),
                "next": NEXT_BY_STATE[state].format(group=args.group)}

    return in_run(args, execute)


def _summary(context: RunContext, compared: dict) -> str:
    texts = context.texts
    lines = [texts.text(f"group.{compared['state']}", group=compared["group"], count=len(compared["members"]))]
    if compared["missing_platforms"]:
        lines.append(texts.text("group.missing_platforms", platforms=", ".join(compared["missing_platforms"])))
    silent = [member["machine"] for member in compared["members"] if member["outcome"] is None]
    if silent:
        lines.append(texts.text("group.silent", machines=", ".join(silent)))
    unclean = [member["machine"] for member in compared["members"] if member["cleaned_up"] is False]
    if unclean:
        lines.append(texts.text("group.not_cleaned", machines=", ".join(unclean)))
    return "\n".join(lines)


def _table(compared: dict) -> str:
    """Markdown for the user and for an issue: one row per check, one column per machine's system (no machine name leaves this computer)"""
    members = compared["members"]
    headers = ["check", *(_system_label(member) for member in members), "state"]
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for row in compared["rows"]:
        cells = [row["check"], *(row["results"][member["machine"]] for member in members), row["state"]]
        lines.append("| " + " | ".join(str(cell).replace("|", "/") for cell in cells) + " |")
    return "\n".join(lines)


def _system_label(member: dict) -> str:
    saved = machines.find(member["machine"])
    fallback = machines.this_os() if member["machine"] == machines.HERE else (saved.os if saved and saved.os else "other machine")
    return " ".join(part for part in (member["os"] or fallback, member["arch"]) if part).replace("|", "/")


def register(commands_parser, common: argparse.ArgumentParser) -> None:
    compare = commands_parser.add_parser("compare", parents=[common, run_option_parser()],
                                         help="results of one check on several machines, side by side")
    compare.add_argument("group", help="group id, e.g. g1 (add --on answers it)")
    compare.set_defaults(handler=cmd_compare)
