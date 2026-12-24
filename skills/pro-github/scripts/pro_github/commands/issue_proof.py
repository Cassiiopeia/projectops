"""issue-proof: the "Done when" lines of an issue, each proven, missing, deferred or moved, with the comments that prove them.
Read-only (finish-issue's check)."""
from __future__ import annotations

from common.emit import emit
from common.evidence import EVIDENCE_LEVELS, LEVEL_BLOCK, LEVEL_OFF, read_evidence_settings
from common.done_when import STATES, unchecked_task_items
from common.gh_client import GitHubAPIError
from common.visual_issue import review_visual_evidence, visual_warning
from pro_github.issue_evidence import (
    DEFERRED_HINT, EVIDENCE_HINT, RESULT_COMMENT_HINT, check_bodies, count_line_proofs, load_repo_evidence_settings, review_issue_lines,
)
from pro_github.registry import Command
from pro_github.responses import api_error, missing_pat


# What to do with open task items when the issue has no "Done when" section
UNCHECKED_HINT = ("tick the body's open task items that are done, with their proof in a comment, "
                  "or write a \"Done when\" section")


def cmd_issue_proof(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    settings = (read_evidence_settings(None, LEVEL_OFF) if args.evidence_level == LEVEL_OFF
                else load_repo_evidence_settings(api, args.owner, args.repo, pat, args.evidence_level))
    try:
        comments = api.get_issue_comments(args.owner, args.repo, args.number, pat)
        issue = None if settings["level"] == LEVEL_OFF else api.get_issue(args.owner, args.repo, args.number, pat)
    except GitHubAPIError as error:
        return api_error(error)
    done_when = review_issue_lines(issue, comments, settings["level"]) if issue else None
    visual = review_visual_evidence(issue, comments) if issue else None
    evidence = check_bodies([comment.get("body", "") for comment in comments], settings)
    count_line_proofs(evidence, done_when)
    missing = done_when["missing_proof"] + done_when["not_done"] if done_when else []
    states = done_when["states"] if done_when else None
    # A line can be missing without a missing_proof or not_done entry (not matched in the newest result comment, warn)
    missing += [entry for entry in (states or {}).get("missing", []) if not _is_listed(entry, missing)]
    deferred = (states or {}).get("deferred", [])
    # Without a "Done when" section a task list is the only statement of the work: an open item is not proven
    unchecked = unchecked_task_items(issue.get("body")) if issue and done_when is None else []
    is_proven = not (evidence["is_missing"] or missing or deferred or unchecked)
    # A UI issue without a picture, GIF or recording is a warning here, never part of is_proven
    visual_line = visual_warning(args.number, visual) if visual else None
    code = ("proven" if is_proven else "proof_missing" if missing or evidence["is_missing"]
            else "lines_deferred" if deferred else "unchecked_items")
    return emit({
        # ok is false only where finish-issue would refuse, so a caller can gate on it
        "ok": is_proven or code in ("lines_deferred", "unchecked_items") or not _is_refused(settings["level"], evidence, missing, states),
        "code": code, "is_proven": is_proven, "level": settings["level"], "missing_proof": missing,
        "lines": states, "evidence_found": evidence["evidence_found"], "done_when": done_when, "visual": visual,
        "unchecked_items": unchecked,
        "warnings": settings["warnings"] + ([visual_line] if visual_line else []),
        "summary": _summary(args.number, code, states, missing + unchecked),
        "next": (None if is_proven else RESULT_COMMENT_HINT if missing
                 else EVIDENCE_HINT if evidence["is_missing"]
                 else DEFERRED_HINT.format(owner=args.owner, repo=args.repo, number=args.number) if deferred
                 else UNCHECKED_HINT),
    })


def _is_listed(entry: str, missing: list[str]) -> bool:
    """Whether a "line N: text" state entry already has a missing_proof or not_done entry for the same line"""
    prefix = entry.split(":", 1)[0] + ":"
    return any(item.startswith(prefix) for item in missing)


def _is_refused(level: str, evidence: dict, missing: list[str], states: dict | None) -> bool:
    """Whether finish-issue would refuse: a missing line at warn or block, no result evidence at block"""
    if level == LEVEL_OFF:
        return False
    return bool(states and states["missing"]) or (level == LEVEL_BLOCK and bool(evidence["is_missing"] or missing))


def _summary(number: int, code: str, states: dict | None, missing: list[str]) -> str:
    if not states:
        return f"#{number} {code}" + (f": {'; '.join(missing)}" if missing else "")
    counts = ", ".join(f"{len(states[state])} {state}" for state in STATES if states[state])
    named = "; ".join(states["missing"] + states["deferred"])
    return f"#{number} {code} ({counts or 'no lines'})" + (f": {named}" if named else "")


def _configure_issue_proof(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("number", type=int)
    parser.add_argument("--evidence-level", choices=EVIDENCE_LEVELS, default=None,
                        help="override the repo evidence level for this run")


COMMANDS = [
    Command(name="issue-proof", help="show each \"Done when\" line with its proof comments and what is missing (read-only)",
            run=cmd_issue_proof, configure=_configure_issue_proof),
]
