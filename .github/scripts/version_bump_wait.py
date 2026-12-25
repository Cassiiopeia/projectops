#!/usr/bin/env python3
"""Direct push: wait for the VERSION-CONTROL bump before a store run judges the branch

wait_for_bump (finished bump run), is_unbuilt_bump (own bump with no woken run). API failure = do not wait
"""
from __future__ import annotations

import os
import sys
import time
import urllib.error
from pathlib import Path

import github_api

BUMP_WORKFLOW = "PROJECT-COMMON-VERSION-CONTROL.yaml"
# The bump run may queue behind another one (concurrency group); the store job itself allows 30 minutes
MAXIMUM_WAIT_SECONDS = 900
POLL_SECONDS = 10
# A run shows up in the list a few seconds after its event
APPEAR_ATTEMPTS = 3


def _say(message: str) -> None:
    print(message, file=sys.stderr)


def _get(path: str):
    """GET /repos/{this repository}/{path}; None when it cannot be read"""
    url = f"{github_api.API_ROOT}/repos/{os.environ.get('GITHUB_REPOSITORY', '')}/{path}"
    try:
        return github_api.request("GET", url, os.environ.get("GITHUB_TOKEN", ""))
    except (urllib.error.URLError, OSError, ValueError) as error:
        _say(f"::warning::Could not read {path.split('?')[0]} ({type(error).__name__}), not waiting for the version bump")
        return None


def wait_for_bump(sleep=time.sleep, clock=time.monotonic) -> dict | None:
    """Wait for the VERSION-CONTROL run of GITHUB_SHA (push runs only)"""
    sha = os.environ.get("GITHUB_SHA", "")
    is_push = os.environ.get("GITHUB_EVENT_NAME") == "push"
    if not (is_push and sha and os.environ.get("GITHUB_TOKEN") and Path(".github/workflows", BUMP_WORKFLOW).is_file()):
        return None
    deadline = clock() + MAXIMUM_WAIT_SECONDS
    missing = 0
    while clock() < deadline:
        found = _get(f"actions/workflows/{BUMP_WORKFLOW}/runs?head_sha={sha}&event=push")
        if found is None:
            return None
        runs = found.get("workflow_runs") or []
        if not runs:
            missing += 1
            if missing >= APPEAR_ATTEMPTS:
                return None   # this push did not start it (ignored paths, another branch)
        elif runs[0].get("status") == "completed":
            return runs[0]
        else:
            _say("Waiting for the version bump of this push before judging the version")
        sleep(POLL_SECONDS)
    _say("::warning::The version bump did not finish in time, judging the version as it is")
    return None


def is_unbuilt_bump(branch: str, bump_run: dict, sleep=time.sleep) -> bool:
    """True: the branch moved only by this commit's bump and no woken run of this workflow will build it"""
    sha = os.environ.get("GITHUB_SHA", "")
    compared = _get(f"compare/{sha}...{branch}")
    commits = (compared or {}).get("commits") or []
    if not commits:
        return False
    first = commits[0]
    is_own_bump = ([parent.get("sha") for parent in first.get("parents") or []] == [sha]
                   and "[skip ci]" in str((first.get("commit") or {}).get("message")))
    if not is_own_bump:
        return False   # a later push or release: its own run builds it
    workflow_file = os.environ.get("GITHUB_WORKFLOW_REF", "").split("@")[0].rsplit("/", 1)[-1]
    since = bump_run.get("run_started_at") or bump_run.get("created_at") or ""
    for _ in range(APPEAR_ATTEMPTS):
        found = _get(f"actions/workflows/{workflow_file}/runs?event=workflow_dispatch&branch={branch}&per_page=10")
        if found is None:
            return False
        if any(str(run.get("created_at") or "") >= since for run in found.get("workflow_runs") or []):
            return False
        sleep(POLL_SECONDS)
    _say("No run was woken for the version bump, so this run builds")
    return True
