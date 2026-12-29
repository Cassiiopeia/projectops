"""store-state: what both stores show now, what a release would do per store, and what changed since the last look.

Read-only: nothing is submitted and no setting is changed. Public listings are read without a key; review states need
the store keys in the environment (ASC_KEY_ID, ASC_ISSUER_ID, ASC_KEY_PATH|ASC_KEY_BASE64,
GOOGLE_PLAY_SERVICE_ACCOUNT_JSON_BASE64). What cannot be read is "unknown", never guessed.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

_PLUGIN_ROOT = Path(__file__).resolve().parents[3]
# Store readers are the workflow scripts themselves: one source for how a store state is read
sys.path.insert(0, str(_PLUGIN_ROOT / ".github" / "scripts"))
sys.path.insert(0, str(_PLUGIN_ROOT / "scripts"))

import play_review_gate as play  # noqa: E402
import store_deploy_config as config  # noqa: E402
import store_deploy_switchboard as switchboard  # noqa: E402
import store_review as rules  # noqa: E402
from common import gh_client as client  # noqa: E402
from common.config import get_github_pat  # noqa: E402
from common.emit import emit  # noqa: E402
from common.github_rest.transport import _API_BASE  # noqa: E402
from common.projectops_paths import work_dir  # noqa: E402

PLATFORMS = ("ios", "android")
STORE_NAMES = {"ios": "App Store", "android": "Google Play"}
RELEASE_WORKFLOWS = {"ios": r"(?<!TEST-)TESTFLIGHT\.ya?ml$", "android": r"ANDROID-PLAYSTORE-CICD\.ya?ml$"}
# Deploy modes that end in a review submission
SUBMIT_MODES = ("store_submit", "appstore_submit")
IOS_REVIEW_STATES = ("WAITING_FOR_REVIEW", "IN_REVIEW")
IOS_REJECTED_STATES = ("REJECTED", "METADATA_REJECTED")
IOS_PUBLIC_STATES = ("READY_FOR_SALE", "READY_FOR_DISTRIBUTION")
IOS_APPROVED_STATES = ("PENDING_DEVELOPER_RELEASE", "PENDING_APPLE_RELEASE")
IOS_LOOKUP_COUNTRIES = ("us", "kr")
HTTP_TIMEOUT_SECONDS = 20
GIT_TIMEOUT_SECONDS = 60
WORKFLOW_FOLDER = ".github/workflows"
# Seconds between two looks of --wait (reviews take hours)
WATCH_INTERVAL_SECONDS = 300


def _http(url: str) -> tuple[int, str]:
    """(status, body); status 0 when the request itself failed"""
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "projectops-store-state"})
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as answer:
            return answer.status, answer.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, ""
    except (OSError, ValueError):
        return 0, ""


def public_listing(platform: str, app_id: str | None) -> tuple[bool | None, str | None]:
    """(is public, version) from the store's public side; None = could not tell"""
    if not app_id:
        return None, None
    if platform == "android":
        status, _ = _http(f"https://play.google.com/store/apps/details?id={app_id}&hl=en")
        return ({200: True, 404: False}.get(status), None)
    is_answered = False
    for country in IOS_LOOKUP_COUNTRIES:
        status, body = _http(f"https://itunes.apple.com/lookup?bundleId={app_id}&country={country}")
        try:
            results = json.loads(body)["results"] if status == 200 else None
        except (ValueError, KeyError):
            results = None
        if results:
            return True, results[0].get("version")
        is_answered = is_answered or results is not None
    return (False if is_answered else None), None


def review_states(platform: str, app_id: str | None, section: dict, root: Path,
                  warnings: list[str]) -> list[tuple[str, str]] | None:
    """[(version, state)] from the store API; None when there is no key or the lookup failed"""
    if platform == "android":
        releases, unread_reason = play.read_releases(section, root, None)
        if releases is None:
            warnings.append(f"Google Play review state unknown: {unread_reason}")
        return None if releases is None else [
            (str(each.get("releaseName", "?")), str(each.get("releaseLifecycleState", "")).removeprefix(play.STATE_PREFIX))
            for each in releases]
    versions = rules.read_app_store_versions(app_id or "")
    if versions is None:
        warnings.append("App Store review state unknown: no App Store Connect key or bundle id, or the lookup failed")
    return None if versions is None else [
        (str(each.get("version") or "?"), str(each.get("appVersionState") or each.get("appStoreState") or ""))
        for each in versions]


def summarize(public: bool | None, public_version: str | None, states: list | None) -> dict:
    """Facts of one store: public, public_version, in_review, approved, rejected, phase"""
    states = states or []
    pick = lambda names: next((version for version, state in states if state in names), None)
    in_review = pick(IOS_REVIEW_STATES + play.REVIEW_STATES)
    rejected = pick(IOS_REJECTED_STATES + ("NOT_APPROVED",))
    released = pick(IOS_PUBLIC_STATES + (play.PUBLISHED,))
    is_public = public if public is not None else (True if released else None)
    if is_public:
        phase = "public"
    elif in_review:
        phase = "first_review"
    elif rejected:
        phase = "rejected"
    else:
        phase = "not_public" if is_public is False else "unknown"
    return {"public": is_public, "public_version": public_version or released, "in_review": in_review,
            "rejected": rejected, "approved": pick(IOS_APPROVED_STATES + ("APPROVED_NOT_PUBLISHED",)), "phase": phase, "is_review_readable": bool(states)}


def submit_setting(platform: str, data: dict | None, variables: dict) -> tuple[bool, bool]:
    """(an automatic release submits to review, the owner already recorded an answer in store-deploy.json)"""
    section = (data or {}).get(platform) or {}
    mode = variables.get(f"{platform.upper()}_DEPLOY_MODE") or config.resolve(data, platform).get("DEPLOY_MODE") or "store_only"
    override, _ = config.push_policy(data, platform, False, mode)
    return override.get("DEPLOY_MODE", mode) in SUBMIT_MODES, "auto_submit_on_push" in section


def decide(rows: dict[str, dict], previous: dict) -> tuple[list[str], list[str]]:
    """(news since the last look, what to do or ask now), in plain English for the agent to translate"""
    news, todo = [], []
    for platform, row in rows.items():
        store, before = STORE_NAMES[platform], previous.get(platform) or {}
        if before and row["public"] and before.get("phase") in ("first_review", "not_public", "rejected"):
            news.append(f"{store}: the app is public now ({row['public_version'] or 'version unknown'}); the first review has ended")
        elif before and row["public_version"] and before.get("public_version") not in (None, row["public_version"]):
            news.append(f"{store}: version {row['public_version']} is public now")
        if row["approved"] and before and before.get("approved") != row["approved"]:
            news.append(f"{store}: version {row['approved']} was approved and waits to be released")
        if row["rejected"] and before.get("rejected") != row["rejected"]:
            news.append(f"{store}: version {row['rejected']} was rejected; the reason is only in the store console")
        is_first_review_over = row["public"] and before.get("phase") == "first_review"
        is_hold_accepted = bool(row["held"]) and before.get("accepted_hold") == row["held"]
        if row["public"] and not is_hold_accepted and (row["held"] or is_first_review_over):
            todo.append(f"{store}: ask \"It is public. Release a new version now, and submit it for review automatically?\""
                        + (f" It is held: {row['held']}." if row["held"] else ""))
        elif row["phase"] == "first_review":
            todo.append(f"{store}: its first review is running; leave it alone and release the other store")
        elif row["phase"] == "rejected":
            todo.append(f"{store}: fix the rejection before releasing to it")
    for platform, row in rows.items():
        others = [each for name, each in rows.items() if name != platform and each["submits"]]
        if row["public"] and not row["submits"] and others and not row["is_answered"]:
            todo.append(f"{STORE_NAMES[platform]}: the other store submits to review automatically and this one does not; "
                        "ask once whether it should too, and record the answer with store_deploy_config.py set")
    return news, todo


def _detect_app_id(platform: str, root: Path, section: dict, variables: dict) -> str | None:
    if platform == "android":
        return play.find_package_name(section, root)
    named = os.environ.get("IOS_BUNDLE_ID") or variables.get("IOS_BUNDLE_ID")
    if named:
        return named
    project = root / "ios" / "Runner.xcodeproj" / "project.pbxproj"
    if not project.is_file():
        return None
    found = re.findall(r"PRODUCT_BUNDLE_IDENTIFIER = ([^;$\"]+);", project.read_text(encoding="utf-8", errors="replace"))
    # The app's own id is the shortest one; extensions and tests append to it
    return min((each for each in found if not each.endswith("Tests")), key=len, default=None)


def _github_facts(owner: str, repo: str, warnings: list[str]) -> tuple[dict, set[str]]:
    """(repository variables, paths of workflows that are switched off)"""
    pat = get_github_pat(owner, repo) if owner and repo else None
    if not pat:
        warnings.append("no GitHub token: repository variables and switched-off workflows were not read")
        return {}, set()
    base = f"{_API_BASE}/repos/{owner}/{repo}/actions"
    try:
        variables = client._request("GET", f"{base}/variables?per_page=30", None, pat).get("variables", [])
        workflows = client._request("GET", f"{base}/workflows?per_page=100", None, pat).get("workflows", [])
    except client.GitHubAPIError as error:
        warnings.append(f"GitHub not read: {error}")
        return {}, set()
    return ({each["name"]: each["value"] for each in variables},
            {each["path"] for each in workflows if str(each.get("state", "")).startswith("disabled")})


def _git(root: Path, *args: str) -> str | None:
    """stdout of a git command, None when it failed"""
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=GIT_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def release_files(root: Path, branch: str, warnings: list[str]) -> tuple[dict | None, dict[str, str], str]:
    """(store-deploy.json, {release or other workflow file name: text}, where they were read)
    From the fetched release branch: that is what deploys. The local folder only when the branch cannot be read."""
    ref = f"origin/{branch}"
    commit = None
    if _git(root, "fetch", "--quiet", "origin", branch) is not None:
        commit = (_git(root, "rev-parse", "--short", ref) or "").strip() or None
    listed = _git(root, "ls-tree", "--name-only", ref, f"{WORKFLOW_FOLDER}/") if commit else None
    if listed is None:
        behind = (_git(root, "rev-list", "--count", f"HEAD..{ref}") or "").strip()
        source = f"local folder, {behind or 'unknown'} commits behind {ref}"
        warnings.append(f"{ref} could not be read: settings come from the local folder and may be old")
        workflows = {path.name: path.read_text(encoding="utf-8", errors="replace")
                     for path in (root / WORKFLOW_FOLDER).glob("*.y*ml")}
        return config.load(str(root / config.DEFAULT_PATH)), workflows, source
    workflows = {Path(path).name: _git(root, "show", f"{ref}:{path}") or ""
                 for path in listed.splitlines() if re.search(r"\.ya?ml$", path)}
    text = _git(root, "show", f"{ref}:{config.DEFAULT_PATH}")
    data = None
    if text is not None:
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "store-deploy.json"
            copy.write_text(text, encoding="utf-8")
            data = config.load(str(copy))
    return data, workflows, f"{ref}@{commit}"


def look(root: Path, owner: str, repo: str, bundle_id: str | None, branch: str,
         warnings: list[str]) -> tuple[dict[str, dict], str]:
    """(one row per store this repo releases to, where the settings were read)"""
    data, workflows, source = release_files(root, branch, warnings)
    found = {platform: [name for name in workflows if re.search(pattern, name, re.IGNORECASE)]
             for platform, pattern in RELEASE_WORKFLOWS.items()}
    if not any(found.values()):
        return {}, source
    variables, disabled = _github_facts(owner, repo, warnings)
    rows = {}
    for platform in PLATFORMS:
        if not found[platform]:
            continue
        section = (data or {}).get(platform) or {}
        app_id = (bundle_id if platform == "ios" else None) or _detect_app_id(platform, root, section, variables)
        states = review_states(platform, app_id, section, root, warnings)
        row = summarize(*public_listing(platform, app_id), states)
        row["submits"], row["is_answered"] = submit_setting(platform, data, variables)
        off = [name for name in found[platform] if f"{WORKFLOW_FOLDER}/{name}" in disabled]
        row["held"] = f"workflow {off[0]} is switched off" if off else None
        rows[platform] = row
    # A workflow input default can beat store-deploy.json: the same check as store_deploy_config.py check
    released = {name: workflows[name] for names in found.values() for name in names}
    warnings.extend(switchboard.check(data, released, variables)["problems"])
    return rows, source


def _memory_path(owner: str, repo: str) -> Path:
    return work_dir("store-state") / f"{owner}__{repo}.json"


def cmd_store_state(args, detect_owner_repo, read_release_branch) -> int:
    root = Path(args.project_root or os.getcwd()).resolve()
    owner, repo = detect_owner_repo(root)
    path = _memory_path(owner or "local", repo or root.name)
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = {}
    branch = read_release_branch(root)
    deadline = time.monotonic() + args.wait
    while True:
        warnings: list[str] = []
        rows, source = look(root, owner, repo, args.bundle_id, branch, warnings)
        news, todo = decide(rows, previous)
        if news or not rows or time.monotonic() + WATCH_INTERVAL_SECONDS > deadline:
            break
        time.sleep(WATCH_INTERVAL_SECONDS)
    if rows:
        for name, row in rows.items():
            # The owner's "keep it held" stays until the reason changes
            accepted = row["held"] if args.keep_held == name else (previous.get(name) or {}).get("accepted_hold")
            if accepted and accepted == row["held"]:
                row["accepted_hold"] = accepted
        # A row that could not be read keeps what was seen before, so a later change is still noticed
        kept = {name: (previous.get(name) if row["phase"] == "unknown" and previous.get(name) else row) for name, row in rows.items()}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(kept, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = "no store release workflow in this repo" if not rows else "; ".join(
        f"{STORE_NAMES[name]}: {row['phase']}" + (f" {row['public_version']}" if row["public_version"] else "")
        + (f", {row['in_review']} in review" if row["in_review"] else "")
        + ("" if row["is_review_readable"] else ", review state unknown")
        + (", submits to review" if row["submits"] else ", stops before review") for name, row in rows.items())
    if rows:
        summary += f" (settings from {source})"
    return emit({"ok": True, "code": "ok", "summary": summary, "stores": rows, "settings_source": source, "news": news, "todo": todo,
                 "warnings": warnings, "next": "show one table row per store, tell the news first, then ask the todo questions; "
                 "change no setting without the owner's answer" if rows else "go on as usual, say nothing about stores"})
