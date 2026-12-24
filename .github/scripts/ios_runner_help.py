#!/usr/bin/env python3
"""A job that got no runner fails without saying why in the run: say what to run instead (read-only, stdlib).

Reads this run's jobs and their annotations with GITHUB_TOKEN (actions: read, checks: read).
Always exits 0: it only explains a failure that already happened.

With --rerun (from a workflow_run workflow, RUN_ID and RUN_ATTEMPT set) it reruns the failed jobs of a first attempt
when every one of them got no runner: such a job ran no step, so nothing was built or uploaded.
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


def request(path: str, method: str = "GET") -> bytes:
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    call = urllib.request.Request(f"{api}{path}", method=method, headers={
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(call, timeout=30) as response:
        return response.read()


def get(path: str) -> dict | list:
    return json.loads(request(path))


def post(path: str) -> None:
    request(path, "POST")


def failed_jobs(repository: str, run_id: str, attempt: str) -> tuple[list[str], list[str]]:
    """Names of the failed or cancelled jobs: (those that never got a runner, the others)"""
    without_runner, others = [], []
    for job in get(f"/repos/{repository}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100")["jobs"]:
        if job.get("conclusion") not in ("failure", "cancelled"):
            continue
        notes = get(f"/repos/{repository}/check-runs/{job['id']}/annotations")
        is_not_acquired = any(NOT_ACQUIRED in (note.get("message") or "") for note in notes)
        (without_runner if is_not_acquired else others).append(job["name"])
    return without_runner, others


def rerun_once() -> int:
    """Rerun the failed jobs of attempt 1 only, so a second shortage never loops"""
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    try:
        run_id, attempt = os.environ["RUN_ID"], os.environ["RUN_ATTEMPT"]
        if attempt != "1":
            print(f"Attempt {attempt}: only a first attempt is rerun automatically.")
            return 0
        without_runner, others = failed_jobs(repository, run_id, attempt)
        if not without_runner or others:
            print(f"Not rerun: {len(without_runner)} job(s) without a runner, {len(others)} failed for another reason.")
            return 0
        post(f"/repos/{repository}/actions/runs/{run_id}/rerun-failed-jobs")
    except (OSError, KeyError, ValueError) as error:
        print(f"::warning::Could not rerun the jobs that got no runner: {error}")
        return 0
    print(f"::notice title=Rerun once::No runner was given to {', '.join(without_runner)}: rerunning the failed jobs.")
    return 0


def advice(jobs: list[str], workflow_file: str, ref: str) -> str:
    return (f"No runner was given to: {', '.join(jobs)}. Nothing is wrong with the code. Run it again on another runner:\n"
            f"  gh workflow run {workflow_file} --ref {ref} -f runner={FALLBACK_RUNNER} -f xcode_version={FALLBACK_XCODE}\n"
            f"or Actions > this workflow > Run workflow, runner = {FALLBACK_RUNNER}, xcode_version = {FALLBACK_XCODE}.\n"
            f"Xcode {FALLBACK_XCODE} builds with the iOS 26 SDK.")


def main(argv: list[str] | None = None) -> int:
    if "--rerun" in (sys.argv[1:] if argv is None else argv):
        return rerun_once()
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    try:
        jobs, _ = failed_jobs(repository, os.environ["GITHUB_RUN_ID"], os.environ.get("GITHUB_RUN_ATTEMPT", "1"))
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
