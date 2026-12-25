"""`review-diff` — what a change touches, before the lead reads it: a pull request or a git range, read only
Resolve the change (pull request: GitHub, then a fetch) > diff > facts
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional, Union

from . import diff_facts, strings
from .issue_proof import GITHUB_CLI_PATH_ENV, GITHUB_CLI_TIMEOUT_SECONDS
from .projectops_paths import projectops_home
from .refusal import Refusal

PULL_URL = re.compile(r"^https://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)/?$")
PULL_NUMBER = re.compile(r"^#?(\d+)$")
ORIGIN_URL = re.compile(r"github\.com[:/]([\w.-]+)/([\w.-]+?)(\.git)?/?$")
GIT_TIMEOUT_SECONDS = 120


def _git(folder: Path, *arguments: str) -> Union[str, Refusal]:
    try:
        done = subprocess.run(["git", "-C", str(folder), "-c", "core.quotepath=false", *arguments], capture_output=True,
                              encoding="utf-8", errors="replace", timeout=GIT_TIMEOUT_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        return Refusal("review_git_failed", {"reason": type(error).__name__})
    if done.returncode != 0:
        return Refusal("review_git_failed", {"reason": (done.stderr.strip().splitlines() or ["git failed"])[-1]})
    return done.stdout


def _github(folder: Path, number: str, *arguments: str) -> Union[dict, Refusal]:
    """One read of the pro-github CLI about a pull request"""
    cli = os.environ.get(GITHUB_CLI_PATH_ENV) or str(projectops_home() / "bin" / "projectops_cli.py")
    try:
        done = subprocess.run([sys.executable, cli, "github", *arguments], capture_output=True, encoding="utf-8",
                              errors="replace", timeout=GITHUB_CLI_TIMEOUT_SECONDS, cwd=str(folder),
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"}, check=False)
        answer = json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        return Refusal("review_pull_unread", {"number": number, "reason": type(error).__name__})
    if not answer.get("ok"):
        return Refusal("review_pull_unread", {"number": number, "reason": answer.get("summary") or answer.get("code")})
    return answer


def _pull_request(folder: Path, owner: str, repo: str, number: str) -> Union[dict, Refusal]:
    """The pull request with its comments"""
    detail = _github(folder, number, "get-pr", owner, repo, number)
    if isinstance(detail, Refusal):
        return detail
    listed = _github(folder, number, "list-comments", owner, repo, number)
    if isinstance(listed, Refusal):
        return listed
    return {**detail["pr"], "comments": listed["comments"]}


def _resolve(folder: Path, reference: str) -> Union[tuple, Refusal]:
    """(git range, pull request or None) from a pull request number or URL, or a range as git takes it"""
    url, number = PULL_URL.match(reference), PULL_NUMBER.match(reference)
    if not url and not number:
        if ".." not in reference or reference.startswith("-"):
            return Refusal("review_bad_reference", {"reference": reference})
        return reference, None
    origin = _git(folder, "remote", "get-url", "origin")
    if isinstance(origin, Refusal):
        return origin
    found = ORIGIN_URL.search(origin.strip())
    if url:
        owner, repo, pull = url.groups()
        # The diff comes from this checkout, so it has to be the pull request's repository
        if not found or (found[1].lower(), found[2].lower()) != (owner.lower(), repo.lower()):
            return Refusal("review_other_repo", {"repo": f"{owner}/{repo}"})
    elif found:
        owner, repo, pull = found[1], found[2], number[1]
    else:
        return Refusal("review_bad_reference", {"reference": reference})
    request = _pull_request(folder, owner, repo, pull)
    if isinstance(request, Refusal):
        return request
    for wanted in (f"pull/{pull}/head", request["base"]):
        fetched = _git(folder, "fetch", "--quiet", "origin", wanted)
        if isinstance(fetched, Refusal):
            return fetched
    # An older pro-github answers without base_sha: the base branch still works for an open pull request
    return f"{request.get('base_sha') or 'origin/' + request['base']}...{request['head_sha']}", request


def review(folder: Path, reference: str, is_move_only: bool) -> Union[dict, Refusal]:
    resolved = _resolve(folder, reference)
    if isinstance(resolved, Refusal):
        return resolved
    span, request = resolved
    diff = _git(folder, "diff", "--unified=0", "--no-renames", "--no-ext-diff", "--no-color", span, "--")
    if isinstance(diff, Refusal):
        return diff
    files = diff_facts.parse(diff)
    rows = diff_facts.file_rows(files)
    pull = diff_facts.pull_request_facts(request["title"], request["body"], request["comments"]) if request else None
    facts = {"range": span, "files": rows,
             "classes": {name: [row["path"] for row in rows if row["class"] == name]
                         for name in diff_facts.CLASS_ORDER if any(row["class"] == name for row in rows)},
             "tests_touched": [row["path"] for row in rows if row["class"] == "test"],
             "pull_request": {"number": request["number"], **pull} if request else None}
    if is_move_only or (pull and pull["claims_move_only"]):
        facts["move"] = diff_facts.left_over(files)
    return facts


def _summary(texts: strings.Strings, facts: dict) -> str:
    counts = ", ".join(f"{name} {len(paths)}" for name, paths in facts["classes"].items())
    lines = [texts.text("review_diff.files", count=len(facts["files"]), counts=counts or "-"),
             texts.text("review_diff.tests", count=len(facts["tests_touched"]))]
    move = facts.get("move")
    if move:
        lines.append(texts.text("review_diff.move", removed=move["removed_count"], added=move["added_count"],
                                comments=move["comment_lines"]))
        lines += [f"  {sign} {row['path']}:{row['line']} {row['text']}"
                  for sign, side in (("-", "removed"), ("+", "added")) for row in move[side]]
    pull = facts["pull_request"]
    if pull:
        lines.append(texts.text("review_diff.code_consult_present" if pull["has_code_consult_line"]
                                else "review_diff.code_consult_missing"))
        lines.append(texts.text("review_diff.evidence", kinds=", ".join(pull["evidence"])) if pull["evidence"]
                     else texts.text("review_diff.evidence_missing"))
    return "\n".join(lines)


def cmd_review_diff(args) -> dict:
    texts = strings.Strings(args.lang or "en")
    facts = review(Path(args.repo).expanduser() if args.repo else Path.cwd(), args.reference, args.is_move_only)
    if isinstance(facts, Refusal):
        return {"ok": False, "code": facts.code, "details": facts.details,
                "summary": texts.text(f"refusal.{facts.code}", **facts.details),
                "next": "review-diff <pull request number or URL | base..head> [--repo folder]"}
    return {"ok": True, "code": "ok", **facts, "summary": _summary(texts, facts),
            "next": "read the diff yourself; these are facts, not a verdict"}


def register(commands, common: argparse.ArgumentParser) -> None:
    parser = commands.add_parser("review-diff", parents=[common],
                                 help="what a pull request or a git range touches: risk classes, tests, left-over lines, expected lines")
    parser.add_argument("reference", help="pull request number or URL, or a git range such as origin/main...HEAD")
    parser.add_argument("--move-only", dest="is_move_only", action="store_true",
                        help="list the lines a move would not explain (also done when the pull request says it only moves)")
    parser.add_argument("--repo", help="folder of the repository (default: here)")
    parser.set_defaults(handler=cmd_review_diff)
