"""issue-proof: the "Done when" lines of an issue with the comments that prove them. Read-only (finish-issue's check)."""
from __future__ import annotations

from common.emit import emit
from common.evidence import EVIDENCE_LEVELS, LEVEL_BLOCK, LEVEL_OFF, read_evidence_settings
from common.gh_client import GitHubAPIError
from pro_github.issue_evidence import (
    EVIDENCE_HINT, RESULT_COMMENT_HINT, check_bodies, count_line_proofs, load_repo_evidence_settings, review_issue_lines,
)
from pro_github.registry import Command
from pro_github.responses import api_error, missing_pat


def cmd_issue_proof(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    settings = (read_evidence_settings(None, LEVEL_OFF) if args.evidence_level == LEVEL_OFF
                else load_repo_evidence_settings(api, args.owner, args.repo, pat, args.evidence_level))
    try:
        comments = api.get_issue_comments(args.owner, args.repo, args.number, pat)
        done_when = (None if settings["level"] == LEVEL_OFF
                     else review_issue_lines(api, args.owner, args.repo, args.number, pat, comments, settings["level"]))
    except GitHubAPIError as error:
        return api_error(error)
    evidence = check_bodies([comment.get("body", "") for comment in comments], settings)
    count_line_proofs(evidence, done_when)
    missing = done_when["missing_proof"] + done_when["not_done"] if done_when else []
    is_proven = not (evidence["is_missing"] or missing)
    code = "proven" if is_proven else "proof_missing"
    return emit({
        # ok is false only where finish-issue would refuse, so a caller can gate on it
        "ok": is_proven or settings["level"] != LEVEL_BLOCK,
        "code": code, "is_proven": is_proven, "level": settings["level"], "missing_proof": missing,
        "evidence_found": evidence["evidence_found"], "done_when": done_when, "warnings": settings["warnings"],
        "summary": (f"#{args.number} {code}" + (f": {'; '.join(missing)}" if missing else "")),
        "next": None if is_proven else (RESULT_COMMENT_HINT if missing else EVIDENCE_HINT),
    })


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
