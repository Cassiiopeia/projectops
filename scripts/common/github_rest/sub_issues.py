"""Sub-issues: list the children of a parent issue, attach one, read an issue's REST id (sub-issues take the id, not the number)."""

from __future__ import annotations

from common import gh_client as client
from common.github_rest.transport import _API_BASE

# Statuses that mean the repo or plan has no sub-issues API, so a task list in the body stands in for it
SUB_ISSUES_UNAVAILABLE_STATUSES = (404, 410)


def _child_row(item: dict) -> dict:
    return {
        "number": item["number"], "title": item["title"], "url": item.get("html_url"), "state": item.get("state"),
        "state_reason": item.get("state_reason"),
        "assignees": [person["login"] for person in item.get("assignees") or []],
    }


def list_sub_issues(owner: str, repo: str, issue_number: int, pat: str) -> list[dict]:
    """Children of a parent issue in GitHub's order (pages followed). Raises GitHubAPIError 404 where sub-issues are off"""
    found: list[dict] = []
    page = 1
    while True:
        items = client._request(
            "GET", f"{_API_BASE}/repos/{owner}/{repo}/issues/{issue_number}/sub_issues?per_page=100&page={page}", None, pat)
        found += [_child_row(item) for item in items or []]
        if len(items or []) < 100:
            return found
        page += 1


def get_issue_id(owner: str, repo: str, issue_number: int, pat: str) -> int:
    """REST id of an issue (the number is per repo, the id is global)"""
    return client._request("GET", f"{_API_BASE}/repos/{owner}/{repo}/issues/{issue_number}", None, pat)["id"]


def add_sub_issue(owner: str, repo: str, parent_number: int, child_number: int, pat: str) -> dict:
    """Attach one issue of the same repo as a child of the parent > {parent, child}"""
    child_id = client.get_issue_id(owner, repo, child_number, pat)
    client._request("POST", f"{_API_BASE}/repos/{owner}/{repo}/issues/{parent_number}/sub_issues",
                    {"sub_issue_id": child_id}, pat)
    return {"parent": parent_number, "child": child_number}
