"""resume and set-status: read and write the "Status" section of an issue (owner, branch, last step, next step, blockers).

resume is read-only. set-status writes the body section (default) or posts a status comment; --dry-run changes nothing.
"""
from __future__ import annotations

from common.emit import emit
from common.gh_client import GitHubAPIError
from pro_github.issue_status import FIELDS, newest_status, now_text, render_status, replace_status
from pro_github.registry import Command
from pro_github.responses import api_error, missing_pat

# Fields resume returns, in order (updated is when, not what)
_RESUME_FIELDS = ("owner", "branch", "last_step", "next_step", "blockers")
# set-status option dest > field key
_OPTION_FIELDS = {"agent": "owner", "branch": "branch", "last": "last_step", "next": "next_step", "blockers": "blockers"}


def _read(args, api, pat):
    issue = api.get_issue(args.owner, args.repo, args.number, pat)
    comments = api.get_issue_comments(args.owner, args.repo, args.number, pat)
    return issue, comments


def cmd_resume(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    try:
        issue, comments = _read(args, api, pat)
    except GitHubAPIError as error:
        return api_error(error)
    found = newest_status(issue, comments)
    if not found:
        return emit({
            "ok": True, "code": "no_status", "status": None, "issue_state": issue.get("state"),
            "summary": f"#{args.number} has no Status section in its body or comments",
            "next": (f"set-status {args.owner} {args.repo} {args.number} --agent NAME --branch BRANCH --last \"...\" "
                     f"--next \"...\" --blockers none"),
        })
    status = {key: found["status"].get(key) for key in _RESUME_FIELDS}
    said = "; ".join(f"{FIELDS[key][0].lower()}: {status[key] or '-'}" for key in _RESUME_FIELDS)
    return emit({
        "ok": True, "code": "status_found", "status": status, "updated": found["at"], "source": found["source"],
        "source_url": found["url"], "issue_state": issue.get("state"),
        "summary": f"#{args.number} ({issue.get('state')}) {said}",
        "next": f"continue with the next step; check the lines with issue-proof {args.owner} {args.repo} {args.number}",
    })


def cmd_set_status(args, api) -> int:
    given = {key: getattr(args, option) for option, key in _OPTION_FIELDS.items() if getattr(args, option) is not None}
    if not given:
        return emit({"ok": False, "code": "bad_args", "error": "give at least one of --agent --branch --last --next --blockers",
                     "usage": "set-status {owner} {repo} {number} [--agent A] [--branch B] [--last S] [--next S] "
                              "[--blockers S] [--as-comment] [--dry-run]"})
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    try:
        issue, comments = _read(args, api, pat)
    except GitHubAPIError as error:
        return api_error(error)
    # Fields not given keep the newest known value, so resume never loses one
    found = newest_status(issue, comments)
    status = {**dict.fromkeys(FIELDS), **(found["status"] if found else {}), **given, "updated": now_text()}
    target = "comment" if args.as_comment else "body"
    section = "\n".join(render_status(status)) + "\n"
    if args.dry_run:
        return emit({"ok": True, "code": "dry_run", "target": target, "status": status, "section": section,
                     "summary": f"#{args.number} would write the Status section to the {target} (dry run, nothing changed)",
                     "next": "run again without --dry-run to write it"})
    try:
        if args.as_comment:
            written = api.add_comment(args.owner, args.repo, args.number, section, pat)
        else:
            written = api.update_issue(args.owner, args.repo, args.number, pat, body=replace_status(issue.get("body"), status))
    except GitHubAPIError as error:
        return api_error(error)
    return emit({"ok": True, "code": "status_set", "target": target, "status": status, "url": written.get("url"),
                 "summary": f"#{args.number} Status written to the {target}: next step {status['next_step'] or '-'}",
                 "next": f"resume {args.owner} {args.repo} {args.number} reads it back"})


def _configure_resume(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("number", type=int)


def _configure_set_status(parser) -> None:
    _configure_resume(parser)
    parser.add_argument("--agent", default=None, help="Owner field: who or which agent holds the work")
    parser.add_argument("--branch", default=None, help="Branch field: branch or worktree")
    parser.add_argument("--last", default=None, help="Last step field: what was just finished")
    parser.add_argument("--next", default=None, help="Next step field: what comes next")
    parser.add_argument("--blockers", default=None, help="Blockers field: what stops the work, or none")
    parser.add_argument("--as-comment", action="store_true", help="post a status comment instead of editing the body section")
    parser.add_argument("--dry-run", action="store_true", help="show the section that would be written, change nothing")


COMMANDS = [
    Command(name="resume", help="read an issue's Status section: owner, branch, last step, next step, blockers (read-only)",
            run=cmd_resume, configure=_configure_resume),
    Command(name="set-status", help="write an issue's Status section (body, or a comment with --as-comment); --dry-run shows it",
            run=cmd_set_status, configure=_configure_set_status),
]
