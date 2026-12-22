"""umbrella: keep a parent issue's status table of its children (state, owner, proof, blocker) in a marked block.

Children are GitHub sub-issues where the repo has them, otherwise a task list inside the same block.
The proof column is what issue-proof answers for each child. Refresh is idempotent: an unchanged table writes nothing.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json

from common import emit as emit_module
from common.emit import configure_output, emit
from common.gh_client import SUB_ISSUES_UNAVAILABLE_STATUSES, GitHubAPIError
from pro_github.commands import issue_proof
from pro_github.commands.umbrella_block import (
    MODE_SUB_ISSUES, MODE_TASK_LIST, block_children, find_block, find_blocker, find_owner, render_block, replace_block,
    state_text, summarize_proof,
)
from pro_github.issue_evidence import LOOKUP_ERRORS
from pro_github.registry import Command
from pro_github.responses import api_error, missing_pat


def read_issue_proof(api, owner: str, repo: str, number: int) -> dict:
    """issue-proof's own JSON answer for one issue, run in process with its own argument defaults"""
    command = next(command for command in issue_proof.COMMANDS if command.name == "issue-proof")
    parser = argparse.ArgumentParser(add_help=False)
    command.configure(parser)
    args = parser.parse_args([owner, repo, str(number)])
    # The outer call's --brief or --field must not shape this inner answer, and its one-time notice stays for the outer one
    saved = dict(emit_module._output_options)
    configure_output()
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            command.run(args, api)
    finally:
        emit_module._output_options.update(saved)
    lines = buffer.getvalue().strip().splitlines()
    try:
        return json.loads(lines[-1]) if lines else {}
    except json.JSONDecodeError:
        return {"code": "unreadable_answer"}


def _child_row(api, owner: str, repo: str, number: int, pat: str, listed: dict) -> dict:
    """One table row from the child issue, its comments and its issue-proof answer"""
    try:
        issue = api.get_issue(owner, repo, number, pat)
        comments = api.get_issue_comments(owner, repo, number, pat)
    except LOOKUP_ERRORS as error:
        return {"number": number, "title": f"(could not read: {error})", "state": "unknown", "owner": "-",
                "proof": "unknown", "blocker": "-", "url": None, "proof_answer": None}
    proof = read_issue_proof(api, owner, repo, number)
    return {
        "number": number, "title": issue["title"], "url": issue.get("url"),
        "state": state_text(issue["state"], (listed.get(number) or {}).get("state_reason")),
        "owner": find_owner(issue), "proof": summarize_proof(proof), "blocker": find_blocker(issue, comments),
        "proof_answer": {key: proof.get(key) for key in ("code", "is_proven", "missing_proof", "summary")},
    }


def _read_sub_issues(api, owner: str, repo: str, parent: int, pat: str) -> list[dict] | None:
    """Children GitHub lists for the parent, or None where the sub-issues API is not available"""
    try:
        return api.list_sub_issues(owner, repo, parent, pat)
    except GitHubAPIError as error:
        if error.status_code in SUB_ISSUES_UNAVAILABLE_STATUSES:
            return None
        raise


def _failed_attach(number: int, error: GitHubAPIError) -> dict:
    return {"step": "attach", "child": number, "ok": False, "code": f"github_api_{error.status_code}", "detail": str(error)}


def _list_in_task_list(api, owner: str, repo: str, add: list[int], known: list[int], pat: str) -> list[dict]:
    """Where there are no sub-issues: a new child is listed only when its issue can be read > one step each"""
    steps = []
    for number in add:
        try:
            if number not in known:
                api.get_issue(owner, repo, number, pat)
            steps.append({"step": "attach", "child": number, "ok": True, "detail": "listed in the task list (no sub-issues here)"})
        except GitHubAPIError as error:
            steps.append(_failed_attach(number, error))
    return steps


def _attach(api, owner: str, repo: str, parent: int, add: list[int], known: list[int], pat: str,
            is_dry_run: bool) -> list[dict]:
    """Attach new children as sub-issues > one step each"""
    steps = []
    for number in add:
        if number in known:
            steps.append({"step": "attach", "child": number, "ok": True, "detail": "already a sub-issue"})
            continue
        if is_dry_run:
            steps.append({"step": "attach", "child": number, "ok": True, "detail": "would attach as a sub-issue"})
            continue
        try:
            api.add_sub_issue(owner, repo, parent, number, pat)
            steps.append({"step": "attach", "child": number, "ok": True, "detail": "attached as a sub-issue"})
        except GitHubAPIError as error:
            # The sub-issues list answered, so a 404 here is the child (missing, or out of reach), not the feature
            steps.append(_failed_attach(number, error))
    return steps


def refresh_umbrella(api, owner: str, repo: str, parent: int, add: list[int], pat: str, is_dry_run: bool) -> dict:
    """Attach children, build the table and write it into the parent body when it changed > response payload"""
    add = [number for number in dict.fromkeys(add) if number != parent]
    parent_issue = api.get_issue(owner, repo, parent, pat)
    body = parent_issue.get("body") or ""
    listed_children = _read_sub_issues(api, owner, repo, parent, pat)
    steps: list[dict] = []
    mode = MODE_SUB_ISSUES if listed_children is not None else MODE_TASK_LIST
    listed = {child["number"]: child for child in listed_children or []}
    if mode == MODE_SUB_ISSUES:
        known = list(listed)
        steps = _attach(api, owner, repo, parent, add, known, pat, is_dry_run)
    else:
        known = block_children(body)
        steps = _list_in_task_list(api, owner, repo, add, known, pat)
    failed = {step["child"] for step in steps if not step["ok"]}
    children = list(dict.fromkeys(known + [number for number in add if number not in failed]))
    rows = [_child_row(api, owner, repo, number, pat, listed) for number in children]
    block = render_block(rows, mode)
    span = find_block(body)
    new_body = replace_block(body, block)
    is_changed = new_body != body
    # A temporary read failure must not be written into the parent body
    unreadable = [row["number"] for row in rows if row["state"] == "unknown"]
    if unreadable and not is_dry_run:
        steps.append({"step": "table", "ok": False, "code": "child_unreadable",
                      "detail": f"could not read {unreadable}; parent body left as it was, run again"})
    elif is_changed and not is_dry_run:
        api.update_issue(owner, repo, parent, pat, body=new_body)
        steps.append({"step": "table", "ok": True, "detail": "parent body updated (only the marked block)"})
    elif not is_changed:
        steps.append({"step": "table", "ok": True, "detail": "table unchanged, nothing written"})
    failed_steps = [step for step in steps if not step["ok"]]
    code = "planned" if is_dry_run else "unchanged" if not is_changed else "refreshed_partial" if failed_steps else "refreshed"
    return {
        "ok": not failed_steps, "code": code, "mode": mode, "parent": parent, "parent_url": parent_issue.get("url"),
        "dry_run": is_dry_run, "changed": is_changed,
        "summary": (f"#{parent} umbrella ({mode.replace('_', ' ')}): {len(rows)} children, "
                    + ("table would change" if is_dry_run and is_changed else "table changed" if is_changed else "table unchanged")
                    + (" (dry run, nothing written)" if is_dry_run else "")),
        "next": (f"run again without --dry-run to write it: umbrella {owner} {repo} {parent}"
                 + (f" --add {' '.join(map(str, add))}" if add else "") if is_dry_run and is_changed
                 else f"retry the failed attach steps: {', '.join(str(step['child']) for step in failed_steps)}" if failed_steps
                 else None),
        "children": rows, "steps": steps, "failed_steps": failed_steps, "table": block,
        "previous_table": body[span[0]:span[1]] if span else None,
    }


def cmd_umbrella(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    try:
        return emit(refresh_umbrella(api, args.owner, args.repo, args.parent, args.add or [], pat, args.dry_run))
    except GitHubAPIError as error:
        return api_error(error)


def _configure_umbrella(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("parent", type=int, help="parent issue number")
    parser.add_argument("--add", type=int, nargs="+", action="extend", default=[], metavar="CHILD",
                        help="child issue numbers to attach (sub-issue, or the task list where sub-issues are off)")
    parser.add_argument("--refresh", action="store_true",
                        help="rebuild the table from the children (what every call does; kept for a readable command)")
    parser.add_argument("--dry-run", action="store_true", help="show the new table and attach plan, write nothing")


COMMANDS = [
    Command(name="umbrella", help="create or refresh a parent issue's status table of its child issues (sub-issues or a task list)",
            run=cmd_umbrella, configure=_configure_umbrella),
]
