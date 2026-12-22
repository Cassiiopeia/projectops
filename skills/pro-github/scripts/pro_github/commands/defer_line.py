"""defer-line: move one "Done when" line of an issue to a new follow-up issue and mark it "Moved to #N" on the parent.

The follow-up names the parent and the reason; the parent line gets the marker, so both link each other.
--dry-run shows exactly what would be created and edited, and changes nothing.
"""
from __future__ import annotations

from common.done_when import done_when_items, parse_done_when, review_done_when
from common.emit import emit
from common.gh_client import STATUS_LABEL_NAMES, GitHubAPIError
from pro_github.registry import Command
from pro_github.responses import api_error, missing_pat

# Labels never copied to the follow-up: a status label (it starts fresh) and the triage label
_SKIPPED_LABELS = STATUS_LABEL_NAMES | {"needs triage"}
_USAGE = "defer-line {owner} {repo} {number} --line N [--reason \"...\"] [--title T] [--dry-run]"


def _bad(code: str, error: str) -> int:
    return emit({"ok": False, "code": code, "error": error, "usage": _USAGE})


def _proof_suffix(line) -> str:
    """The line's proof words as the parent wrote them, for the follow-up's own Done when line"""
    if line.waived_reason:
        return f" (proof: none, {line.waived_reason})"
    words = line.proofs + line.unknown_words
    return f" (proof: {', '.join(words)})" if words else ""


def follow_up_body(parent: dict, number: int, line, reason: str) -> str:
    return "\n".join([
        "## Background", "",
        f"Moved from #{parent['number']} ({parent['title']}), \"Done when\" line {number}.",
        f"Why it is not done there: {reason}", "",
        "## Done when", "",
        f"- [ ] {line.text}{_proof_suffix(line)}", "",
        "## Related", "",
        f"- #{parent['number']}", "",
    ])


def _deferred_reason(args, api, pat, lines) -> str | None:
    """The reason the newest result comment gives for this line ("Deferred: ..."), when --reason is not given"""
    comments = api.get_issue_comments(args.owner, args.repo, args.number, pat)
    row = review_done_when(lines, comments)["lines"][args.line - 1]
    return row.get("deferred_reason")


def cmd_defer_line(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    try:
        parent = api.get_issue(args.owner, args.repo, args.number, pat)
        lines = parse_done_when(parent.get("body"))
        if not lines:
            return _bad("no_done_when", f"#{args.number} has no \"Done when\" lines")
        if not 1 <= args.line <= len(lines):
            return _bad("bad_line", f"#{args.number} has {len(lines)} \"Done when\" line(s); --line {args.line} is not one")
        line = lines[args.line - 1]
        if line.moved_to:
            return emit({"ok": True, "code": "already_moved", "follow_up": line.moved_to,
                         "summary": f"#{args.number} line {args.line} is already moved to #{line.moved_to}", "next": None})
        reason = args.reason or _deferred_reason(args, api, pat, lines)
    except GitHubAPIError as error:
        return api_error(error)
    if not reason:
        return _bad("missing_reason", "give --reason, or mark the line \"Deferred: <reason>\" in the newest result comment")

    body_lines = (parent.get("body") or "").replace("\r\n", "\n").split("\n")
    # Same parse as above, so --line N marks the Nth line even when another line has the same text
    index = done_when_items(body_lines)[args.line - 1][0]
    plan = {
        "title": args.title or f"{line.text} (follow-up of #{args.number})",
        "body": follow_up_body(parent, args.line, line, reason),
        "labels": [label for label in parent.get("labels") or [] if label not in _SKIPPED_LABELS],
        "assignees": parent.get("assignees") or [],
    }
    before = body_lines[index]
    if args.dry_run:
        return emit({
            "ok": True, "code": "dry_run", "would_create": plan,
            "would_edit_parent": {"number": args.number, "line": args.line, "before": before,
                                  "after": f"{before.rstrip()} — Moved to #<new issue>"},
            "summary": f"#{args.number} line {args.line} would move to a new issue \"{plan['title']}\" (dry run, nothing changed)",
            "next": "run again without --dry-run to create it",
        })

    try:
        # A rerun after a failed parent mark reuses the follow-up it already filed
        created = next((found for found in api.search_issues(args.owner, args.repo, plan["title"], pat)
                        if found["state"] == "open" and found["title"] == plan["title"]), None)
        created = created or api.create_issue(args.owner, args.repo, plan["title"], plan["body"], plan["labels"], pat,
                                              assignees=plan["assignees"] or None)
    except GitHubAPIError as error:
        return api_error(error)
    steps = [{"step": "create_follow_up", "ok": True, "number": created["number"], "url": created["url"]}]
    body_lines[index] = f"{before.rstrip()} — Moved to #{created['number']}"
    try:
        api.update_issue(args.owner, args.repo, args.number, pat, body="\n".join(body_lines))
        steps.append({"step": "mark_parent", "ok": True, "line": body_lines[index]})
    except GitHubAPIError as error:
        steps.append({"step": "mark_parent", "ok": False, "code": f"github_api_{error.status_code}", "detail": str(error)})
    is_marked = steps[-1]["ok"]
    return emit({
        "ok": is_marked, "code": "moved" if is_marked else "moved_partial", "steps": steps,
        "follow_up": {"number": created["number"], "url": created["url"], "title": created["title"],
                      "skipped_labels": created.get("skipped_labels", [])},
        "parent_line": {"before": before, "after": body_lines[index]},
        "summary": f"#{args.number} line {args.line} moved to #{created['number']}" + ("" if is_marked else
                   "; the parent line is not marked yet"),
        "next": (f"finish-issue {args.owner} {args.repo} {args.number} closes once every other line is proven or moved"
                 if is_marked else f"add \" — Moved to #{created['number']}\" to line {args.line} of #{args.number} "
                                   f"(update-issue), do not run defer-line again"),
    })


def _configure_defer_line(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("number", type=int)
    parser.add_argument("--line", type=int, required=True, help="the \"Done when\" line number, from 1 (issue-proof lists them)")
    parser.add_argument("--reason", default=None,
                        help="why it cannot be done here (default: the line's \"Deferred: ...\" in the newest result comment)")
    parser.add_argument("--title", default=None, help="follow-up title (default: the line text, follow-up of the parent)")
    parser.add_argument("--dry-run", action="store_true", help="show the follow-up and the parent edit, change nothing")


COMMANDS = [
    Command(name="defer-line", help="move a \"Done when\" line to a new linked follow-up issue (marks Moved to #N); --dry-run shows it",
            run=cmd_defer_line, configure=_configure_defer_line),
]
