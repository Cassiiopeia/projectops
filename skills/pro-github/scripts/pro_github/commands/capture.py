"""capture: turn a list of requests into issues. Each request is matched against open and recently closed issues first;
a match on an open issue gets a comment with the new ask instead of a new issue. Plan only unless --apply.

The issue body uses the repo's own template headings (read from .github/ISSUE_TEMPLATE on the default branch).
"""
from __future__ import annotations

from pathlib import Path

from common.done_when import creation_hints
from common.emit import emit
from common.gh_branch import strip_issue_decorations
from common.gh_client import GitHubAPIError
from common.memory import RELATED, SIMILAR, overlap, words
from pro_github.commands.capture_requests import (
    CAPTURE_MARKER, ISSUE_TYPES, Request, Template, build_body, build_extension_comment, build_title, done_when_lines,
    parse_requests, parse_template, template_labels,
)
from pro_github.commands.umbrella import refresh_umbrella
from pro_github.issue_evidence import LOOKUP_ERRORS
from pro_github.registry import Command
from pro_github.responses import missing_pat, split_csv

# Candidates read once per run: open issues, and the most recently closed ones
OPEN_LIMIT = 300
CLOSED_LIMIT = 50
# Words passed to the title search per request (GitHub search wants all of them in the title)
SEARCH_WORDS = 3
# Distinct words two titles must share before they count as related at all (one shared word is chance)
MIN_MATCH_WORDS = 2
# Shared distinct words a duplicate needs, unless the shorter title is wholly inside the other
MIN_DUPLICATE_WORDS = 3
TEMPLATE_PATH = ".github/ISSUE_TEMPLATE/{name}.md"


def _match(request_title: str, candidate_title: str) -> tuple[float, bool]:
    """(score, is duplicate). Score: share of the shorter title's distinct words found in the other, 0 below two shared.

    A duplicate scores at least SIMILAR and shares three words, or every word of the shorter title:
    two common words such as "release build" alone are only related, and the plan shows them for the owner to link
    """
    candidate = strip_issue_decorations(candidate_title)
    shared = len(words(request_title) & words(candidate))
    if shared < MIN_MATCH_WORDS:
        return 0.0, False
    score = round(overlap({"how": request_title}, {"how": candidate}, min_words=MIN_MATCH_WORDS), 2)
    return score, score >= SIMILAR and (shared >= MIN_DUPLICATE_WORDS or score == 1.0)


def _search_words(title: str) -> str:
    return " ".join(sorted(words(title), key=lambda word: (-len(word), word))[:SEARCH_WORDS])


def _read_candidates(api, owner: str, repo: str, requests: list[Request], pat: str, warnings: list[str]) -> dict[int, dict]:
    """Open issues, recently closed issues and each request's title search, by number"""
    found: dict[int, dict] = {}
    try:
        for issue in api.list_issues(owner, repo, pat, state="open", limit=OPEN_LIMIT, with_body=True):
            found[issue["number"]] = {**issue, "state": "open"}
    except LOOKUP_ERRORS as error:
        warnings.append(f"could not list open issues for the duplicate check: {error}")
    try:
        for issue in api.list_closed_issues(owner, repo, pat, limit=CLOSED_LIMIT):
            found.setdefault(issue["number"], {**issue, "state": "closed"})
    except LOOKUP_ERRORS as error:
        warnings.append(f"could not list recently closed issues for the duplicate check: {error}")
    for request in requests:
        keywords = _search_words(request.plain_title)
        if not keywords:
            continue
        try:
            for issue in api.search_issues(owner, repo, keywords, pat):
                found.setdefault(issue["number"], issue)
        except LOOKUP_ERRORS as error:
            warnings.append(f"title search failed for request {request.index} ({keywords}): {error}")
    return found


def _read_templates(api, owner: str, repo: str, requests: list[Request], pat: str, warnings: list[str]) -> dict:
    templates: dict[str, Template | None] = {}
    for name in sorted({ISSUE_TYPES[request.type][2] for request in requests}):
        path = TEMPLATE_PATH.format(name=name)
        try:
            templates[name] = parse_template(api.get_repo_file_text(owner, repo, path, pat), path)
        except LOOKUP_ERRORS as error:
            templates[name] = None
            warnings.append(f"could not read {path}: {error}")
        if templates[name] is None:
            warnings.append(f"{path} not found: English default headings are used for {name} requests")
    return templates


def _filed_issue(candidates: dict[int, dict], request: Request) -> int | None:
    """The issue already filed for this request: its capture marker is in the body"""
    marker = CAPTURE_MARKER.format(key=request.key)
    return next((number for number, issue in candidates.items() if marker in (issue.get("body") or "")), None)


def _was_captured(api, owner: str, repo: str, number: int, request: Request, pat: str) -> bool:
    """Whether the target issue already holds this request (its marker in the body or a comment)"""
    marker = CAPTURE_MARKER.format(key=request.key)
    try:
        issue = api.get_issue(owner, repo, number, pat)
        comments = api.get_issue_comments(owner, repo, number, pat)
    except LOOKUP_ERRORS:
        return False
    return marker in (issue.get("body") or "") or any(marker in (comment.get("body") or "") for comment in comments)


def _decide(request: Request, candidates: dict[int, dict], planned: list[dict]) -> dict:
    """new issue, or extends an open issue / an earlier request of this file, with the reason"""
    scored = sorted(((*_match(request.plain_title, issue["title"]), number) for number, issue in candidates.items()),
                    key=lambda item: (-item[0], item[2]))
    related = [{"number": number, "title": candidates[number]["title"], "state": candidates[number].get("state"),
                "score": score} for score, _, number in scored if score >= RELATED][:4]
    if request.extends:
        title = (candidates.get(request.extends) or {}).get("title")
        return {"action": "extends", "target": request.extends, "score": None, "related": related,
                "reason": "named in the requests file" + (f": {title}" if title else "")}
    if request.is_forced_new:
        return {"action": "new", "target": None, "score": None, "related": related, "reason": "new: yes in the requests file"}
    duplicates = [(score, number) for score, is_duplicate, number in scored if is_duplicate]
    best_open = next(((score, number) for score, number in duplicates if candidates[number].get("state") == "open"), None)
    best_closed = next(((score, number) for score, number in duplicates if candidates[number].get("state") == "closed"), None)
    batch = max(((match[0], earlier) for earlier in planned if earlier["action"] == "new"
                 and (match := _match(request.plain_title, earlier["plain_title"]))[1]),
                key=lambda item: item[0], default=None)
    if best_open and (not batch or best_open[0] >= batch[0]):
        score, number = best_open
        return {"action": "extends", "target": number, "score": score, "related": related,
                "reason": f"open #{number} matches ({score}): {candidates[number]['title']}"}
    if batch:
        score, earlier = batch
        return {"action": "extends", "target": None, "target_request": earlier["index"], "score": score,
                "related": related, "reason": f"same ask as request {earlier['index']} of this file ({score})"}
    if best_closed:
        score, number = best_closed
        return {"action": "new", "target": None, "score": score, "related": related, "follows_closed": number,
                "reason": f"closed #{number} matches ({score}); a closed issue is not extended, the new issue links it"}
    top = related[0] if related else None
    return {"action": "new", "target": None, "score": top["score"] if top else 0.0, "related": related,
            "reason": f"no open issue matches (closest #{top['number']} at {top['score']}, only related)" if top
            else "no similar issue found"}


def _plan(api, owner: str, repo: str, requests: list[Request], pat: str, warnings: list[str]) -> list[dict]:
    candidates = _read_candidates(api, owner, repo, requests, pat, warnings)
    templates = _read_templates(api, owner, repo, requests, pat, warnings)
    planned: list[dict] = []
    for request in requests:
        template = templates[ISSUE_TYPES[request.type][2]]
        decision = _decide(request, candidates, planned)
        title = build_title(request, template)
        related_numbers = list(dict.fromkeys(request.related + [item["number"] for item in decision["related"]
                                                                 if item["number"] != decision.get("target")]))
        related_text = [f"#{number}" + (" (closed, this follows it up)" if number == decision.get("follows_closed") else "")
                        for number in related_numbers]
        _, line_hints = done_when_lines(request)
        entry = {"index": request.index, "key": request.key, "title": title, "plain_title": request.plain_title,
                 "type": request.type, **decision, "related_numbers": related_numbers, "hints": line_hints}
        held_by = _filed_issue(candidates, request)
        if not held_by and decision["action"] == "extends" and decision["target"] \
                and _was_captured(api, owner, repo, decision["target"], request, pat):
            held_by = decision["target"]
        if held_by:
            entry.update(action="already_captured", target=held_by, reason=f"#{held_by} already holds this request (capture marker)")
        if entry["action"] == "new":
            body = build_body(request, template, related_text)
            labels = list(dict.fromkeys(template_labels(template) + request.labels))
            entry.update(body=body, labels=labels,
                         hints=line_hints + [hint for hint in creation_hints(title, body, labels) if "Done when" not in hint])
        elif entry["action"] == "extends":
            entry["comment"] = build_extension_comment(request)
        planned.append(entry)
    return planned


def _plan_line(entry: dict) -> str:
    if entry["action"] == "new":
        return f"{entry['index']}. new issue: {entry['title']} ({entry['reason']})"
    if entry["action"] == "already_captured":
        return f"{entry['index']}. nothing to do: {entry['reason']}"
    target = f"#{entry['target']}" if entry.get("target") else f"request {entry['target_request']}"
    return f"{entry['index']}. extends {target} with a comment: {entry['plain_title']} ({entry['reason']})"


def _error_code(error: Exception) -> str:
    return f"github_api_{error.status_code}" if isinstance(error, GitHubAPIError) else "network"


def _apply(api, owner: str, repo: str, planned: list[dict], assignees: list[str], pat: str) -> list[dict]:
    """Write the plan: create the new issues, comment on the extended ones. A failure stays on its request"""
    created: dict[int, int] = {}
    for entry in planned:
        try:
            if entry["action"] == "new":
                result = api.create_issue(owner, repo, entry["title"], entry["body"], entry["labels"], pat, assignees)
                created[entry["index"]] = result["number"]
                entry.update(written=True, number=result["number"], url=result["url"])
                if result.get("skipped_labels"):
                    entry["label_warning"] = f"labels the repo does not have were left out: {', '.join(result['skipped_labels'])}"
            elif entry["action"] == "extends":
                target = entry["target"] or created.get(entry["target_request"])
                if target is None:
                    entry.update(written=False, error=f"request {entry['target_request']} was not filed, nothing to extend")
                    continue
                result = api.add_comment(owner, repo, target, entry["comment"], pat)
                entry.update(written=True, number=target, target=target, comment_url=result["url"])
        except LOOKUP_ERRORS as error:
            entry.update(written=False, error=str(error), code=_error_code(error))
    return planned


def _summary(planned: list[dict], is_applied: bool) -> str:
    new = [entry for entry in planned if entry["action"] == "new"]
    extended = [entry for entry in planned if entry["action"] == "extends"]
    done = [entry for entry in planned if entry["action"] == "already_captured"]
    if is_applied:
        filed = ", ".join(f"#{entry['number']}" for entry in new if entry.get("written")) or "none"
        linked = ", ".join(f"#{entry['number']}" for entry in extended if entry.get("written")) or "none"
        text = f"{len(planned)} requests: filed {filed}; extended {linked}"
    else:
        targets = ", ".join(f"#{entry['target']}" if entry.get("target") else f"request {entry['target_request']}"
                            for entry in extended)
        text = (f"{len(planned)} requests: {len(new)} new issues, {len(extended)} extend existing"
                + (f" ({targets})" if targets else "") + " (dry run, nothing written)")
    return text + (f"; {len(done)} already captured" if done else "")


def cmd_capture(args, api) -> int:
    path = Path(args.requests_file)
    if not path.exists():
        return emit({"ok": False, "code": "requests_file_not_found", "error": f"requests file not found: {args.requests_file}",
                     "path_attempted": str(path.resolve())})
    requests, errors = parse_requests(path.read_text(encoding="utf-8"), is_json=path.suffix.lower() == ".json" or None)
    if errors:
        return emit({"ok": False, "code": "bad_requests_file", "error": "; ".join(errors), "errors": errors,
                     "hint": "format: skills/pro-github/references/capture-umbrella.md §Requests file"})
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    warnings: list[str] = []
    planned = _plan(api, args.owner, args.repo, requests, pat, warnings)
    payload = {"dry_run": not args.apply, "plan": [_plan_line(entry) for entry in planned], "requests": planned,
               "warnings": warnings, "umbrella": None}
    if not args.apply:
        if args.umbrella:
            payload["umbrella"] = {"parent": args.umbrella, "detail": "new and extended issues would be attached as children"}
        return emit({**payload, "code": "planned", "summary": _summary(planned, False),
                     "next": "show the plan to the owner; after their yes run the same command with --apply"})
    _apply(api, args.owner, args.repo, planned, split_csv(args.assignees) if args.assignees else [], pat)
    failed = [entry for entry in planned if entry["action"] in ("new", "extends") and not entry.get("written")]
    if args.umbrella:
        # Already captured ones too: a rerun attaches what the failed run could not
        children = [entry.get("number") or entry["target"] for entry in planned
                    if entry.get("written") or entry["action"] == "already_captured"]
        try:
            payload["umbrella"] = refresh_umbrella(api, args.owner, args.repo, args.umbrella, children, pat, False)
        except LOOKUP_ERRORS as error:
            payload["umbrella"] = {"ok": False, "code": _error_code(error), "error": str(error)}
    umbrella_failed = bool(payload["umbrella"]) and not payload["umbrella"].get("ok")
    return emit({**payload, "ok": not failed and not umbrella_failed,
                 "code": "captured" if not failed and not umbrella_failed else "captured_partial",
                 "failed_requests": [entry["index"] for entry in failed],
                 "summary": _summary(planned, True),
                 "next": (f"rerun with --apply for the failed requests {', '.join(str(entry['index']) for entry in failed)} "
                          "(captured ones are skipped by their marker)" if failed
                          else f"refresh the umbrella: umbrella {args.owner} {args.repo} {args.umbrella}" if umbrella_failed
                          else None)})


def _configure_capture(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("requests_file", help="Markdown (## title per request) or JSON list of requests")
    parser.add_argument("--apply", action="store_true",
                        help="file the new issues and comment on the extended ones (default: plan only, nothing written)")
    parser.add_argument("--umbrella", type=int, default=None, metavar="PARENT",
                        help="attach every filed or extended issue to this parent issue and refresh its status table")
    parser.add_argument("--assignees", default=None, help="assignees csv for the new issues")


COMMANDS = [
    Command(name="capture", help="turn a list of requests into issues: duplicates extend the open issue, plan only unless --apply",
            run=cmd_capture, configure=_configure_capture),
]
