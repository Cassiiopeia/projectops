"""evidence-gaps: closed done issues with no result evidence in their comments or the body's result sections. Read-only.

Also lists UI issues with no picture, GIF or recording as visual_gaps (info: they are not counted as gaps)."""
from __future__ import annotations

import argparse
import datetime

from common.emit import emit
from common.evidence import LEVEL_OFF, LEVEL_WARN, body_result_sections, describe_kinds
from common.gh_client import LABEL_ALIAS_GROUPS, STATUS_LABEL_NAMES, GitHubAPIError
from common.visual_issue import VISUAL_EVIDENCE_HINT, review_visual_evidence
from pro_github.issue_evidence import EVIDENCE_HINT, check_bodies, load_repo_evidence_settings
from pro_github.registry import Command
from pro_github.responses import api_error, missing_pat


def _alias_group(name: str) -> frozenset:
    """Status label > every notation of it (English standard and Korean legacy)"""
    return frozenset(next(group for group in LABEL_ALIAS_GROUPS if name in group))


# An issue with a cancelled label is never "done"
_DONE_LABELS = _alias_group("status: done")
_CANCELLED_LABELS = _alias_group("status: cancelled")
# Default number of closed done issues inspected (each with comments costs one more API call)
DEFAULT_LIMIT = 30


def _date_arg(value: str) -> str:
    """YYYY-MM-DD > ISO timestamp at 00:00 UTC (GitHub since format)"""
    try:
        return datetime.datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%dT00:00:00Z")
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {value!r}") from None


def is_done_issue(issue: dict) -> bool:
    """Closed as done: a done label, or closed as completed without any status label. Cancelled and not planned never count"""
    labels = set(issue.get("labels") or [])
    if labels & _CANCELLED_LABELS or issue.get("state_reason") == "not_planned":
        return False
    if labels & _DONE_LABELS:
        return True
    return issue.get("state_reason") == "completed" and not labels & STATUS_LABEL_NAMES


def cmd_evidence_gaps(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    # Every setting except level off applies; off still lists gaps because the command is asked for explicitly
    settings = load_repo_evidence_settings(api, args.owner, args.repo, pat)
    kind_settings = dict(settings, level=LEVEL_WARN) if settings["level"] == LEVEL_OFF else settings

    # Closed issues > done only > comments and the body's result sections (the rest of the body is the problem) > kinds found
    try:
        closed = api.list_closed_issues(args.owner, args.repo, pat, since=args.since, limit=args.scan)
    except GitHubAPIError as error:
        return api_error(error)
    done_issues = [issue for issue in closed if is_done_issue(issue)][:args.limit]
    gaps, visual_gaps, with_evidence, warnings = [], [], 0, list(settings["warnings"])
    for issue in done_issues:
        bodies: list[str] = []
        if issue["comments_count"]:
            try:
                bodies = [comment.get("body", "") for comment in api.get_issue_comments(args.owner, args.repo, issue["number"], pat)]
            except GitHubAPIError as error:
                warnings.append(f"#{issue['number']}: could not read comments ({error}); left out of the result")
                continue
        bodies += body_result_sections(issue.get("body") or "")
        result = check_bodies(bodies, kind_settings)
        visual = review_visual_evidence(issue, [{"body": body} for body in bodies])
        if visual["is_missing"]:
            visual_gaps.append({"number": issue["number"], "title": issue["title"], "url": issue["url"],
                                "closed_at": issue["closed_at"], "reasons": visual["reasons"]})
        if result["is_missing"]:
            gaps.append({"number": issue["number"], "title": issue["title"], "url": issue["url"], "closed_at": issue["closed_at"]})
        else:
            with_evidence += 1

    return emit({
        "code": "evidence_gaps" if gaps else "no_gaps",
        "checked": len(done_issues),
        "with_evidence": with_evidence,
        "gaps": gaps,
        "count": len(gaps),
        "visual_gaps": visual_gaps,
        "visual_gaps_count": len(visual_gaps),
        "visual_gaps_note": (f"info only, not counted as gaps: these look like UI changes and no comment has a picture, GIF or recording. "
                             f"{VISUAL_EVIDENCE_HINT}" if visual_gaps else None),
        "level": settings["level"],
        "kinds_checked": describe_kinds(kind_settings["kinds"]),
        "since": args.since,
        "warnings": warnings,
        "summary": (f"{len(gaps)} of {len(done_issues)} closed done issues have no result evidence"
                    + (f"; {len(visual_gaps)} look like UI changes with no picture, GIF or recording (info)" if visual_gaps else "")),
        "next": (f"backfill each listed issue: {EVIDENCE_HINT}" if gaps
                 else "nothing to backfill in this range (widen with --since or --limit)"
                 + ("; UI issues in visual_gaps would gain from a capture or GIF (optional)" if visual_gaps else "")),
    })


def _configure_evidence_gaps(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("--since", type=_date_arg, default=None, metavar="YYYY-MM-DD",
                        help="only issues closed on or after this date")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                        help=f"maximum closed done issues to check (default {DEFAULT_LIMIT})")


def _run(args, api) -> int:
    if args.limit < 1:
        return emit({"ok": False, "code": "bad_args", "error": "--limit must be 1 or more",
                     "usage": "evidence-gaps {owner} {repo} [--since YYYY-MM-DD] [--limit N]"})
    # Closed issues scanned to find enough done ones (cancelled and unlabeled ones are skipped)
    args.scan = args.limit * 3
    return cmd_evidence_gaps(args, api)


COMMANDS = [
    Command(name="evidence-gaps", help="list closed done issues with no result evidence (read-only, for backfilling)",
            run=_run, configure=_configure_evidence_gaps),
]
