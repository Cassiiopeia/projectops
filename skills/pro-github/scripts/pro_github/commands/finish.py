"""finish-issue: swap the status label and close in one command. Reports how far it got even if a step fails.

With --outcome done it first checks the report comment and result evidence (common/evidence.py, per-repo level), and each
"Done when" line: a missing line refuses (warn and block), a deferred line keeps the issue open at status: in progress,
only proven or moved lines let it close. --post-result also posts the per-line result comment.
An app issue whose newest release note is "Released, device not checked" also stays open until "Seen in release:" follows."""
from __future__ import annotations

import re

from common.emit import emit
from common.evidence import EVIDENCE_LEVELS, LEVEL_BLOCK, LEVEL_OFF, LEVEL_WARN, read_evidence_settings
from common.gh_client import STATUS_LABEL_NAMES, GitHubAPIError
from common.report_comment import REPORT_COMMENT_MARKER
from common.visual_issue import review_visual_evidence, visual_warning
from pro_github.issue_evidence import (
    DEFERRED_HINT, EVIDENCE_HINT, LOOKUP_ERRORS, RESULT_COMMENT_HINT, check_bodies, count_line_proofs, load_repo_evidence_settings, review_issue_lines,
)
from pro_github.registry import Command
from pro_github.responses import missing_pat

# Detect old report comments without the marker: the 2 fixed headings of the output template (heuristic)
_REPORT_TEMPLATE_HEADINGS = ("## 개요", "## 변경 사항")

# Per outcome: (status label to apply, close reason | None=do not close)
_OUTCOMES = {
    "done": ("status: done", "completed"),
    "cancelled": ("status: cancelled", "not_planned"),
    "in-progress": ("status: in progress", None),
}

# Label dropped together with the status swap: an issue whose status moves has been looked at
_TRIAGE_LABEL = "needs triage"

# Hidden line that marks the per-line result comment finish-issue posts
LINE_RESULT_MARKER = "<!-- projectops:line-result -->"

# A comment line about the released build: "not checked" keeps the issue open until a later "seen" line
_RELEASE_NOTE = re.compile(r"^[ \t>*#-]*(?:(?P<unchecked>released, device not checked|배포됨, 기기 미확인)|(?P<seen>seen in release\s*:|배포본 확인\s*:))",
                           re.IGNORECASE | re.MULTILINE)
DEVICE_UNCHECKED_HINT = ("install the released build fresh, check the first real action, comment \"Seen in release: <version, device, "
                         "what was seen>\" with the capture or log, then run finish-issue again")


def cmd_finish_issue(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    status_label, close_reason = _OUTCOMES[args.outcome]
    steps: list[dict] = []

    # Completion review before any change (done only): evidence level block refuses while labels are untouched
    review = _review_completion(args, api, pat) if args.outcome == "done" else None
    lines = review["done_when"]["states"] if review and review["done_when"] else None
    if lines and lines["missing"]:
        return _refuse_lines(args, review, lines)
    if review and review["is_blocked"]:
        return _refuse(args.number, review, steps)
    # A deferred line keeps the issue open in a clear state: in progress, the lines and reasons named
    is_device_unchecked = bool(review and is_release_unseen(review["comment_bodies"]))
    is_kept_open = bool(lines and lines["deferred"]) or is_device_unchecked
    if is_kept_open:
        status_label, close_reason = _OUTCOMES["in-progress"]
    if args.post_result and lines:
        steps.append(_post_line_result(args, api, pat, review))

    try:
        current = api.get_issue_labels(args.owner, args.repo, args.number, pat)
    except GitHubAPIError as e:
        return emit({"ok": False, "code": f"github_api_{e.status_code}", "error": str(e), "steps": steps})

    # Swap the status label and drop the triage label (other labels kept)
    wanted = [label for label in current if label not in STATUS_LABEL_NAMES and label != _TRIAGE_LABEL] + [status_label]
    try:
        replaced = api.set_issue_labels(args.owner, args.repo, args.number, wanted, pat)
        if replaced.get("unchanged"):
            steps.append({"step": "labels", "ok": False, "code": "no_valid_labels",
                          "detail": f"could not replace labels: the repo has no status label {status_label}"})
        else:
            steps.append({"step": "labels", "ok": True, "labels": replaced.get("labels")})
    except GitHubAPIError as e:
        steps.append({"step": "labels", "ok": False, "code": f"github_api_{e.status_code}", "detail": str(e)})

    # Close (tried even if the label step failed: a closed issue missing a status label beats an open one with only the label changed)
    if close_reason:
        try:
            api.update_issue(args.owner, args.repo, args.number, pat, state="closed", state_reason=close_reason)
            steps.append({"step": "close", "ok": True, "reason": close_reason})
        except GitHubAPIError as e:
            steps.append({"step": "close", "ok": False, "code": f"github_api_{e.status_code}", "detail": str(e)})

    failed = [step["step"] for step in steps if not step["ok"]]
    warnings = review["warnings"] if review else []
    progress = " > ".join(f"{s['step']} {'ok' if s['ok'] else 'failed'}" for s in steps)
    return emit({
        "ok": not failed,
        "code": (("kept_open_device_unchecked" if is_device_unchecked else "kept_open_deferred") if is_kept_open
                 else "finished") + ("_partial" if failed else ""),
        "steps": steps,
        "failed_steps": failed,
        "warnings": warnings,
        "evidence_found": review["evidence"]["evidence_found"] if review else None,
        "evidence": review["evidence"] if review else None,
        "done_when": review["done_when"] if review else None,
        "visual": review["visual"] if review else None,
        "lines": lines,
        "summary": (f"#{args.number} kept open, released but not checked on a device; {progress}" if is_device_unchecked
                    else f"#{args.number} kept open, {len(lines['deferred'])} line(s) deferred: {'; '.join(lines['deferred'])}; "
                    f"{progress}" if is_kept_open else f"#{args.number} finish: {progress}"),
        "next": (f"retry only the failed steps: {', '.join(failed)} (run finish-issue again or close-issue)" if failed
                 else DEVICE_UNCHECKED_HINT if is_device_unchecked
                 else DEFERRED_HINT.format(owner=args.owner, repo=args.repo, number=args.number) if is_kept_open
                 else RESULT_COMMENT_HINT if review and review["done_when"] and (review["done_when"]["missing_proof"] or review["done_when"]["not_done"])
                 else "add what the warnings name (report with pro-report, result evidence as a comment) on this issue"
                 if warnings else None),
    })


def _refuse(number: int, review: dict, steps: list) -> int:
    """Level block refusal: nothing was changed; names the missing lines when there are any"""
    done_when = review["done_when"] or {}
    missing = done_when.get("missing_proof", []) + done_when.get("not_done", [])
    reason = f"missing proof for {'; '.join(missing)}" if missing else "no result evidence on the issue"
    return emit({
        "ok": False, "code": "evidence_missing", "steps": steps, "failed_steps": [],
        "evidence_found": review["evidence"]["evidence_found"], "evidence": review["evidence"],
        "done_when": review["done_when"], "warnings": review["warnings"],
        "summary": f"#{number} not closed: {reason} (evidence level block)",
        "next": f"{RESULT_COMMENT_HINT if missing else EVIDENCE_HINT}, then run finish-issue again",
    })


def _refuse_lines(args, review: dict, lines: dict) -> int:
    """A "Done when" line is missing (warn and block): nothing was changed; names every missing line"""
    done_when = review["done_when"]
    return emit({
        "ok": False, "code": "lines_missing", "steps": [], "failed_steps": [], "lines": lines,
        "missing_proof": done_when["missing_proof"] + done_when["not_done"],
        "evidence_found": review["evidence"]["evidence_found"], "evidence": review["evidence"],
        "done_when": done_when, "warnings": review["warnings"],
        # What each line lacks comes first: a cut-off output still says what to do
        "summary": (f"#{args.number} not closed: {len(lines['missing'])} line(s) missing. Lacking: "
                    f"{'; '.join(done_when['missing_proof'] + done_when['not_done']) or 'see next'}. "
                    f"Lines: {'; '.join(lines['missing'])}"),
        "next": ("add \"- \" list lines under the \"Done when\" heading of the issue (update-issue), then run finish-issue again"
                 if not done_when["lines"] else f"{RESULT_COMMENT_HINT}; a line that cannot be proven now: mark it Deferred, or move it with "
                 f"defer-line {args.owner} {args.repo} {args.number} --line N --reason \"...\"; then run finish-issue again"),
    })


def line_result_body(rows: list[dict]) -> str:
    """Review rows > the per-line result comment: proven and moved ticked, deferred unticked with its reason"""
    items = []
    for row in rows:
        if row["state"] == "moved":
            items.append(f"- [x] {row['text']} — Moved to #{row['moved_to']}")
        elif row["state"] == "deferred":
            items.append(f"- [ ] {row['text']} — Deferred: {row['deferred_reason']}")
        else:
            items.append(f"- [{'x' if row['state'] == 'proven' else ' '}] {row['text']} — {row['state']}")
    return "\n".join(["## Result (per line)", LINE_RESULT_MARKER, "", *items]) + "\n"


def _post_line_result(args, api, pat: str, review: dict) -> dict:
    """Post the per-line result comment unless the newest comment already says the same"""
    body = line_result_body(review["done_when"]["lines"])
    if review["comment_bodies"] and review["comment_bodies"][-1].strip() == body.strip():
        return {"step": "result_comment", "ok": True, "skipped": "the newest comment is already this result"}
    try:
        posted = api.add_comment(args.owner, args.repo, args.number, body, pat)
        return {"step": "result_comment", "ok": True, "url": posted.get("url")}
    except LOOKUP_ERRORS as error:
        return {"step": "result_comment", "ok": False, "code": f"github_api_{getattr(error, 'status_code', 'network')}", "detail": str(error)}


def is_release_unseen(comment_bodies: list[str]) -> bool:
    """Whether the newest release note of the comments says the released build was not checked"""
    notes = [match for body in comment_bodies for match in _RELEASE_NOTE.finditer(body or "")]
    return bool(notes and notes[-1].group("unchecked"))


def is_report_comment(body: str) -> bool:
    """Whether it is a pro-report comment: has the marker or both template headings (## 개요 · ## 변경 사항)"""
    body = body or ""
    return REPORT_COMMENT_MARKER in body or all(heading in body for heading in _REPORT_TEMPLATE_HEADINGS)


def _review_completion(args, api, pat: str) -> dict:
    """Report and evidence check for --outcome done > {is_blocked, evidence, done_when, visual, warnings}

    Report missing: warning only. Evidence missing: warning (warn), refusal (block), not checked (off). A missing
    "Done when" line is refused by the caller at warn and block (its states). A UI issue with no picture, GIF or recording: warning only at warn and block, never a refusal.
    A failed lookup leaves the check undecided: warning, never a refusal
    """
    settings = (read_evidence_settings(None, LEVEL_OFF) if args.evidence_level == LEVEL_OFF
                else load_repo_evidence_settings(api, args.owner, args.repo, pat, args.evidence_level))
    warnings = list(settings["warnings"])
    try:
        comments = api.get_issue_comments(args.owner, args.repo, args.number, pat)
    except LOOKUP_ERRORS as error:
        warnings.append(f"could not read the issue comments to check the report and evidence: {error}")
        evidence = {"level": settings["level"], "kinds_checked": settings["kinds"], "evidence_found": [],
                    "is_missing": None, "origin": settings["origin"]}
        return {"is_blocked": False, "evidence": evidence, "done_when": None, "visual": None, "warnings": warnings,
                "comment_bodies": []}

    comment_bodies = [comment.get("body", "") for comment in comments]
    if not any(is_report_comment(body) for body in comment_bodies):
        warnings.append(f"#{args.number} has no report comment (heuristic: the marker {REPORT_COMMENT_MARKER} or the "
                        f"'## 개요' + '## 변경 사항' headings). Check that a report was posted with pro-report")
    # Result evidence counts from comments only: the issue body describes the problem, not the result
    evidence = dict(check_bodies(comment_bodies, settings), origin=settings["origin"])
    done_when, visual = None, None
    if settings["level"] != LEVEL_OFF:
        try:
            issue = api.get_issue(args.owner, args.repo, args.number, pat)
            done_when = review_issue_lines(issue, comments, settings["level"])
            visual = review_visual_evidence(issue, comments)
        except LOOKUP_ERRORS as error:
            warnings.append(f"could not read the issue to check its \"Done when\" lines and whether it needs a visual result: {error}")
    count_line_proofs(evidence, done_when)
    if evidence["is_missing"] and settings["level"] == LEVEL_WARN:
        warnings.append(f"#{args.number} has no result evidence (checked: {', '.join(settings['kinds'])}): {EVIDENCE_HINT}")
    missing = done_when["missing_proof"] + done_when["not_done"] if done_when else []
    if done_when:
        warnings += done_when["hints"]
    # A UI issue without a picture, GIF or recording: recommendation at every level but off
    visual_line = visual_warning(args.number, visual) if visual else None
    if visual_line:
        warnings.append(visual_line)
    is_blocked = bool(evidence["is_missing"] or missing) and settings["level"] == LEVEL_BLOCK
    return {"is_blocked": is_blocked, "evidence": evidence, "done_when": done_when, "visual": visual, "warnings": warnings,
            "comment_bodies": comment_bodies}


def _configure_finish_issue(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("number", type=int)
    parser.add_argument("--outcome", choices=sorted(_OUTCOMES), default="done",
                        help="done: status: done + close / cancelled: status: cancelled + close / in-progress: label only")
    parser.add_argument("--evidence-level", choices=EVIDENCE_LEVELS, default=None,
                        help="override the repo evidence level (version.yml metadata.template.options.evidence) for this run")
    parser.add_argument("--post-result", action="store_true",
                        help="done only: post the per-line result comment (proven, deferred, moved) before the label and close")


COMMANDS = [
    Command(name="finish-issue", help="replace the status label and close in one step; done also checks the report and result evidence",
            run=cmd_finish_issue, configure=_configure_finish_issue),
]
