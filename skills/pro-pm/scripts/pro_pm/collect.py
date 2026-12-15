"""Read one repo's issues, pull requests, labels and the comments the overview needs, through the shared GitHub client."""
from __future__ import annotations

import datetime as dt

from common import gh_client
from pro_pm.model import CONTRIBUTOR_LABEL, has_status_scheme, is_done_issue

# Comment reads cost one API call each; this caps them per repo (the rest are listed as unread)
DEFAULT_COMMENT_CALL_LIMIT = 80
# Records read per repo and state
RECORD_LIMIT = 500
# The shared client reads one page of closed PRs; a full page means older merges may be missing
CLOSED_PR_PAGE_SIZE = 50


def day_start(day: str) -> str:
    """YYYY-MM-DD > ISO timestamp 00:00 UTC (GitHub since format)"""
    return dt.datetime.strptime(day, "%Y-%m-%d").strftime("%Y-%m-%dT00:00:00Z")


def collect_repo(owner: str, repo: str, pat: str, since_day: str, comment_call_limit: int = DEFAULT_COMMENT_CALL_LIMIT) -> dict:
    """Repo > snapshot: open issues, issues and PRs changed since the day, label scheme, comments of done and open issues"""
    since = day_start(since_day)
    repo_labels = gh_client.list_labels(owner, repo, pat)
    open_records = gh_client.list_issue_records(owner, repo, pat, state="open", limit=RECORD_LIMIT)
    changed_records = gh_client.list_issue_records(owner, repo, pat, state="all", since=since, limit=RECORD_LIMIT)
    closed_prs = gh_client.list_pulls(owner, repo, pat, state="closed")
    merged_prs = [pr for pr in closed_prs if (pr.get("merged_at") or "") >= since]

    issues_changed = [r for r in changed_records if not r["is_pull_request"]]
    open_issues = [r for r in open_records if not r["is_pull_request"]]
    closed_done = [r for r in issues_changed
                   if r["state"] == "closed" and (r["closed_at"] or "") >= since and is_done_issue(r)]
    wanted = [r for r in closed_done if r["comments_count"]] + [
        r for r in open_issues if r["comments_count"] and CONTRIBUTOR_LABEL not in r["labels"]]
    comments: dict[int, list[str]] = {}
    unread: list[int] = []
    for record in wanted:
        if len(comments) >= comment_call_limit:
            unread.append(record["number"])
            continue
        items = gh_client.get_issue_comments(owner, repo, record["number"], pat)
        comments[record["number"]] = [item.get("body", "") for item in items]
    return {
        "repo": f"{owner}/{repo}", "since_day": since_day, "has_status_scheme": has_status_scheme(repo_labels),
        "open_issues": open_issues, "issues_changed": issues_changed, "merged_prs": merged_prs,
        "is_pr_list_full": len(closed_prs) >= CLOSED_PR_PAGE_SIZE,
        "comments": comments, "unread_comment_numbers": unread,
    }
