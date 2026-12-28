#!/usr/bin/env python3
"""A job that got no runner fails without saying why in the run: rerun it or say why not (stdlib).

Reads the run's jobs and their annotations with GITHUB_TOKEN. Always exits 0: it only acts on a failure that already happened.
Without --rerun (kept for workflows that still call it from the failed run itself) it only prints what to run.

With --rerun (from a workflow_run workflow, RUN_ID and RUN_ATTEMPT set) it reruns the failed jobs when every one of them
got no runner: such a job ran no step, so nothing was built or uploaded. It stops after IOS_RUNNER_MAX_ATTEMPTS, when a
newer run or submission would be overtaken, or when the fallback Xcode can no longer upload; it says why on the PR or
issue of the run. Even attempts use IOS_FALLBACK_RUNNER and IOS_FALLBACK_XCODE when both are set (see the workflows).
"""
from __future__ import annotations

import base64
import datetime
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from i18n.messages import t as message  # noqa: E402

NOT_ACQUIRED = "not acquired by Runner"
# The pair that worked when xcode-27 gave no runner
FALLBACK_RUNNER = "macos-26"
FALLBACK_XCODE = "26.6"
# Attempts in total (the first run included). The default reruns once
DEFAULT_MAX_ATTEMPTS = 2
MAX_ATTEMPTS_LIMIT = 8
REQUIREMENTS_PATH = Path(__file__).resolve().parent / "ios_upload_requirements.json"
# Run names of test builds end with the PR or issue number
RUN_NAME_NUMBER = re.compile(r"\(#(\d+)\)\s*$")


def request(path: str, method: str = "GET", body: dict | None = None) -> bytes:
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    data = json.dumps(body).encode() if body is not None else None
    call = urllib.request.Request(f"{api}{path}", data=data, method=method, headers={
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(call, timeout=30) as response:
        return response.read()


def get(path: str) -> dict | list:
    return json.loads(request(path))


def post(path: str, body: dict | None = None, method: str = "POST") -> None:
    request(path, method, body)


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


def max_attempts() -> int:
    raw = os.environ.get("IOS_RUNNER_MAX_ATTEMPTS", "").strip()
    number = int(raw) if raw.isdigit() else DEFAULT_MAX_ATTEMPTS
    return min(max(number, 1), MAX_ATTEMPTS_LIMIT)


def fallback_pair() -> tuple[str, str] | None:
    """(runner, Xcode) of the configured fallback, only when both are set (the workflows need both)"""
    runner = os.environ.get("IOS_FALLBACK_RUNNER", "").strip()
    xcode = os.environ.get("IOS_FALLBACK_XCODE", "").strip()
    return (runner, xcode) if runner and xcode else None


def too_old_xcode(xcode: str, today: datetime.date | None = None) -> dict | None:
    """The upload requirement in effect today that the given Xcode does not meet, else None"""
    today = today or datetime.date.today()
    rows = json.loads(REQUIREMENTS_PATH.read_text(encoding="utf-8"))["xcode_minimum"]
    current = [row for row in rows if datetime.date.fromisoformat(row["from"]) <= today]
    if not current:
        return None
    row = max(current, key=lambda each: each["from"])
    major = xcode.split(".", 1)[0]
    return row if major.isdigit() and int(major) < row["major"] else None


def newer_run(repository: str, run: dict) -> dict | None:
    """A later run of the same workflow and branch. Test builds (repository_dispatch) share the branch, so only
    runs of the same issue count there."""
    query = f"branch={urllib.parse.quote(run['head_branch'], safe='')}&per_page=50"
    later = get(f"/repos/{repository}/actions/workflows/{run['workflow_id']}/runs?{query}")["workflow_runs"]
    for other in later:
        if other["run_number"] <= run["run_number"] or other.get("conclusion") == "skipped":
            continue
        if run["event"] == "repository_dispatch" and other.get("display_title") != run.get("display_title"):
            continue
        return other
    return None


def submitted_version(repository: str, run: dict) -> str | None:
    """The App Store version that is already at or past this run's version (release runs only), else None.
    Unknown (no key, lookup error, unreadable version) is None: the newer-run check still applies."""
    if run["event"] == "repository_dispatch" or "-TEST-" in run.get("path", "").upper():
        return None
    bundle_id = os.environ.get("IOS_BUNDLE_ID", "").strip()
    try:
        import asc_client
        from ios_release_rules import closed_max, parse_version

        token = asc_client.token_from_env()
        app_id = asc_client.find_app_id(bundle_id, token) if token and bundle_id else None
        if not app_id:
            return None
        content = get(f"/repos/{repository}/contents/version.yml?ref={run['head_sha']}")["content"]
        found = re.search(r'^version:\s*"?([0-9][0-9.]*)', base64.b64decode(content).decode(), re.M)
        reached = closed_max(asc_client.list_app_store_versions(app_id, token), include_submitted=True)
        if found and reached and parse_version(reached) >= parse_version(found.group(1)):
            return reached
    except Exception as error:  # a failed lookup must not block the rerun
        print(f"::warning::Could not compare with App Store Connect: {error}")
    return None


def comment_target(repository: str, run: dict) -> int | None:
    """PR or issue of the run: the number in a test build's run name, else the PR of the released commit"""
    named = RUN_NAME_NUMBER.search(run.get("display_title") or "")
    if named:
        return int(named.group(1))
    if run["event"] != "push":
        return None
    pulls = get(f"/repos/{repository}/commits/{run['head_sha']}/pulls")
    return pulls[0]["number"] if pulls else None


def report(repository: str, run: dict, lines: list[str], is_final: bool) -> None:
    """Say it in the job summary and on the PR or issue. One comment per run is updated; the final word is its own."""
    text = "\n".join(lines)
    print(f"::notice title={message('ios_runner.title')}::{text.replace(chr(10), '%0A')}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(f"## {message('ios_runner.title')}\n\n{text}\n")
    try:
        number = comment_target(repository, run)
        if not number:
            return
        marker = f"<!-- ios-runner:{run['id']}{':final' if is_final else ''} -->"
        body = {"body": f"{marker}\n### {message('ios_runner.title')}\n{text}"}
        comments = get(f"/repos/{repository}/issues/{number}/comments?per_page=100")
        old = next((each for each in comments if marker in (each.get("body") or "")), None)
        if old:
            post(f"/repos/{repository}/issues/comments/{old['id']}", body, "PATCH")
        else:
            post(f"/repos/{repository}/issues/{number}/comments", body)
    except (OSError, KeyError, ValueError) as error:
        print(f"::warning::Could not comment about the missing runner: {error}")


def stop_reason(repository: str, run: dict, attempt: int) -> str | None:
    """Why no further attempt is made, None to rerun"""
    if attempt >= max_attempts():
        return message("ios_runner.stop.attempts", count=attempt)
    later = newer_run(repository, run)
    if later:
        return message("ios_runner.stop.newer_run", url=later["html_url"])
    reached = submitted_version(repository, run)
    if reached:
        return message("ios_runner.stop.submitted", version=reached)
    pair = fallback_pair()
    next_is_fallback = pair is not None and (attempt + 1) % 2 == 0
    if next_is_fallback:
        row = too_old_xcode(pair[1])
        if row:
            return message("ios_runner.stop.old_xcode", xcode=pair[1], major=row["major"], source=row["source"])
    return None


def rerun_without_runner() -> int:
    """Rerun the failed jobs of a run where every failed job got no runner, within the configured attempts"""
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    try:
        run_id, attempt = os.environ["RUN_ID"], int(os.environ["RUN_ATTEMPT"])
        without_runner, others = failed_jobs(repository, run_id, str(attempt))
        if not without_runner or others:
            print(f"Not rerun: {len(without_runner)} job(s) without a runner, {len(others)} failed for another reason.")
            return 0
        run = get(f"/repos/{repository}/actions/runs/{run_id}")
        lines = [message("ios_runner.cause", jobs=", ".join(without_runner), attempt=attempt, url=run["html_url"])]
        reason = stop_reason(repository, run, attempt)
        if reason:
            workflow_file = run["path"].rsplit("/", 1)[-1]
            lines += [reason, message("ios_runner.next", workflow=workflow_file, runner=FALLBACK_RUNNER, xcode=FALLBACK_XCODE)]
            report(repository, run, lines, is_final=True)
            return 0
        pair = fallback_pair()
        runner = pair[0] if pair and (attempt + 1) % 2 == 0 else message("ios_runner.same_runner")
        lines.append(message("ios_runner.retry", attempt=attempt + 1, total=max_attempts(), runner=runner))
        post(f"/repos/{repository}/actions/runs/{run_id}/rerun-failed-jobs")
        report(repository, run, lines, is_final=False)
    except (OSError, KeyError, ValueError) as error:
        print(f"::warning::Could not rerun the jobs that got no runner: {error}")
    return 0


def advice(jobs: list[str], workflow_file: str, ref: str) -> str:
    return (f"No runner was given to: {', '.join(jobs)}. Nothing is wrong with the code. Run it again on another runner:\n"
            f"  gh workflow run {workflow_file} --ref {ref} -f runner={FALLBACK_RUNNER} -f xcode_version={FALLBACK_XCODE}\n"
            f"or Actions > this workflow > Run workflow, runner = {FALLBACK_RUNNER}, xcode_version = {FALLBACK_XCODE}.\n"
            f"Xcode {FALLBACK_XCODE} builds with the iOS 26 SDK.")


def main(argv: list[str] | None = None) -> int:
    if "--rerun" in (sys.argv[1:] if argv is None else argv):
        return rerun_without_runner()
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
