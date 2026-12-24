#!/usr/bin/env python3
"""A job that got no runner fails without saying why in the run: say what to run instead (read-only, stdlib).

Reads this run's jobs and their annotations with GITHUB_TOKEN (actions: read, checks: read).
Always exits 0: it only explains a failure that already happened.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request

NOT_ACQUIRED = "not acquired by Runner"
# The pair that worked when xcode-27 gave no runner
FALLBACK_RUNNER = "macos-26"
FALLBACK_XCODE = "26.6"


def get(path: str) -> dict | list:
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    request = urllib.request.Request(f"{api}{path}", headers={
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def jobs_without_runner(repository: str, run_id: str, attempt: str) -> list[str]:
    """Names of the failed or cancelled jobs that never got a runner"""
    names = []
    for job in get(f"/repos/{repository}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100")["jobs"]:
        if job.get("conclusion") not in ("failure", "cancelled"):
            continue
        notes = get(f"/repos/{repository}/check-runs/{job['id']}/annotations")
        if any(NOT_ACQUIRED in (note.get("message") or "") for note in notes):
            names.append(job["name"])
    return names


def advice(jobs: list[str], workflow_file: str, ref: str) -> str:
    return (f"No runner was given to: {', '.join(jobs)}. Nothing is wrong with the code. Run it again on another runner:\n"
            f"  gh workflow run {workflow_file} --ref {ref} -f runner={FALLBACK_RUNNER} -f xcode_version={FALLBACK_XCODE}\n"
            f"or Actions > this workflow > Run workflow, runner = {FALLBACK_RUNNER}, xcode_version = {FALLBACK_XCODE}.\n"
            f"Xcode {FALLBACK_XCODE} builds with the iOS 26 SDK.")


def main() -> int:
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    try:
        jobs = jobs_without_runner(repository, os.environ["GITHUB_RUN_ID"], os.environ.get("GITHUB_RUN_ATTEMPT", "1"))
    except (OSError, KeyError, ValueError) as error:
        print(f"::warning::Could not read this run's jobs to explain the failure: {error}")
        return 0
    if not jobs:
        print("Every failed job had a runner: read its log.")
        return 0
    workflow_file = os.environ.get("GITHUB_WORKFLOW_REF", "").split("@")[0].rsplit("/", 1)[-1] or "<workflow file>"
    text = advice(jobs, workflow_file, os.environ.get("GITHUB_REF_NAME", "main"))
    print(f"::error title=No runner for the iOS build::{text.replace(chr(10), '%0A')}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(f"## No runner for the iOS build\n\n```\n{text}\n```\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
