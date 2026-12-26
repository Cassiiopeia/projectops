"""store-review: App Store review policy of this repo — status (read-only), set (repo default), release PR mark;
waiting lists the registered repos that hold Play uploads for the production review.

Rules and wording live in store_review.py (generated copy of .github/scripts/store_review.py, edit only the original).
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS_ROOT = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import get_github_pat, load as load_config  # noqa: E402
from common.emit import emit  # noqa: E402
from common import gh_client as client  # noqa: E402
from common.github_rest.transport import _API_BASE  # noqa: E402
from common.gh_client import GitHubAPIError, add_issue_labels, find_open_pr_by_base, get_issue_labels, remove_issue_label  # noqa: E402

import store_review as rules  # noqa: E402

VERSION_YML_NAME = "version.yml"
# Environment variables passed to the optional local App Store Connect lookup (nothing else, never the GitHub token)
ASC_ENV_NAMES = ("ASC_KEY_ID", "ASC_ISSUER_ID", "ASC_KEY_PATH", "ASC_KEY_BASE64")
ASC_LOOKUP_TIMEOUT_SECONDS = 60
ALL_STORE_REVIEW_LABEL_VALUES = rules.PER_RELEASE_POLICIES


def _project_root(project_root_argument: str | None) -> Path:
    if project_root_argument:
        return Path(project_root_argument).resolve()
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        top = ""
    return Path(top) if top else Path.cwd()


def _read_text_keeping_newlines(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def _statement_fields() -> dict:
    return {"statement": rules.INTENT_STATEMENT, "pre_approval": rules.PRE_APPROVED_STATEMENT}


# ───────────────────────────── set ─────────────────────────────

def cmd_store_review_set(args, values: list[str]) -> int:
    """Write the shared or one platform's review_policy (and the owner's statement) into version.yml. No commit, no push"""
    if len(values) != 1:
        return emit({"ok": False, "code": "bad_args", "summary": "store-review set needs exactly one policy",
                     "error": f"usage: store-review set <{'|'.join(rules.POLICIES)}>"})
    policy = values[0]
    root = _project_root(args.project_root)
    path = root / VERSION_YML_NAME
    if not path.is_file():
        return emit({"ok": False, "code": "no_version_yml", "summary": f"{path} does not exist",
                     "error": "run this in a repo that has version.yml (projectops installed)"})
    try:
        before = _read_text_keeping_newlines(path)
        after = rules.set_review_policy(before, policy, args.platform)
    except rules.StoreReviewError as error:
        return emit({"ok": False, "code": "invalid_policy", "summary": str(error), "error": str(error)})
    changed = after != before
    if changed:
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(after)
    return emit({
        "ok": True, "code": "ok", "policy": policy, "changed": changed, "path": str(path), **_statement_fields(),
        "summary": f"store.{args.platform + '.' if args.platform else ''}review_policy is {policy} in version.yml" + (" (written)" if changed else " (unchanged)")
                   + ". Pre-approved by owner: replacing or cancelling an in-review version is a routine action here",
        "next": "commit version.yml with pro-commit and merge it to the release branch: workflows read it from the commit they run on",
    })


# ───────────────────────────── status ─────────────────────────────

def workflows_without_review_policy(root: Path) -> tuple[list[str], bool]:
    """Installed store release workflows that never read the policy (templates older than the feature, or a stack
    without it) and whether none of them reads it"""
    workflows = sorted((root / ".github" / "workflows").glob("*.y*ml"))
    store = [path for path in workflows if re.search(r"TESTFLIGHT|PLAYSTORE-CICD", path.name.upper())
             and not re.search(r"TEST-TESTFLIGHT", path.name.upper())]
    missing = [path.name for path in store if "store_review.py" not in path.read_text(encoding="utf-8", errors="replace")]
    return missing, bool(missing) and len(missing) == len(store)


def unsupported_message(names: list[str]) -> str:
    return (f"this repo's workflows do not support store review policy: {', '.join(names)}. A policy, label or "
            "--store-review changes nothing for them; update the templates (npx projectops) or set the deploy mode by hand")


def _asc_review_state(root: Path, bundle_id: str, policy: str) -> dict | None:
    """Optional local App Store Connect lookup through the repo's installed script. None when it cannot run"""
    script = root / ".github" / "scripts" / "store_review.py"
    if not (script.is_file() and bundle_id and os.environ.get("ASC_KEY_ID") and os.environ.get("ASC_ISSUER_ID")
            and (os.environ.get("ASC_KEY_PATH") or os.environ.get("ASC_KEY_BASE64"))):
        return None
    env = {name: os.environ[name] for name in ("PATH", "HOME", "SYSTEMROOT", "TEMP", "TMP") if name in os.environ}
    env.update({name: os.environ[name] for name in ASC_ENV_NAMES if name in os.environ})
    try:
        output = subprocess.run([sys.executable, str(script), "decide", "--bundle-id", bundle_id, "--policy", policy],
                                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                                timeout=ASC_LOOKUP_TIMEOUT_SECONDS).stdout
        line = next((l for l in reversed(output.splitlines()) if l.strip().startswith("{")), "")
        return json.loads(line) if line else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _online_facts(owner: str, repo: str, root: Path, read_release_branches, warnings: list[str]) -> dict:
    """Release PR label, queue and bundle id from GitHub. Any failure becomes a warning, never an error"""
    facts: dict = {"release_pr": None, "per_release_policy": None, "queue": None, "bundle_id": ""}
    pat = get_github_pat(owner, repo)
    if not pat:
        warnings.append("no GitHub PAT: release PR label and queue not read (register one with /pro-github)")
        return facts
    branches = read_release_branches(root)
    try:
        pull = find_open_pr_by_base(owner, repo, branches["base"], pat, head=branches["head"])
        if pull:
            labels = get_issue_labels(owner, repo, pull["number"], pat)
            facts["release_pr"] = pull["number"]
            facts["per_release_policy"] = rules.policy_from_labels(labels)
    except GitHubAPIError as error:
        warnings.append(f"release PR not read: {error}")
    try:
        refs = client._request("GET", f"{_API_BASE}/repos/{owner}/{repo}/git/matching-refs/tags/{rules.QUEUE_TAG_PREFIX}/ios/", None, pat)
        facts["queue"] = [f"{e['version']} (build {e['build']})" for e in rules.queue_entries_from_refs(refs or [], "ios")]
    except GitHubAPIError as error:
        warnings.append(f"queue not read: {error}")
    try:
        variable = client._request("GET", f"{_API_BASE}/repos/{owner}/{repo}/actions/variables/IOS_BUNDLE_ID", None, pat)
        facts["bundle_id"] = (variable or {}).get("value", "")
    except GitHubAPIError:
        pass   # a secret bundle id is not readable; the caller may pass --bundle-id
    return facts


def cmd_store_review_status(args, values: list[str], read_release_branches, detect_owner_repo) -> int:
    """Read-only: policy, release PR mark, queue, review state (when credentials exist) and what the next release will do"""
    if len(values) not in (0, 2):
        return emit({"ok": False, "code": "bad_args", "summary": "store-review status takes OWNER REPO or nothing",
                     "error": "usage: store-review status [OWNER REPO]"})
    root = _project_root(args.project_root)
    owner, repo = (values[0], values[1]) if values else detect_owner_repo(root)
    path = root / VERSION_YML_NAME
    try:
        version_text = _read_text_keeping_newlines(path) if path.is_file() else ""
        ios_entry, android_entry = (rules.read_review_policy_entry(version_text, platform) for platform in ("ios", "android"))
    except rules.StoreReviewError as error:
        return emit({"ok": False, "code": "invalid_policy", "summary": str(error), "error": str(error)})
    file_policy, file_key = ios_entry or (None, "store.review_policy")
    android_policy = android_entry[0] if android_entry else rules.DEFAULT_POLICY
    unsupported, is_unsupported = workflows_without_review_policy(root)
    warnings: list[str] = [unsupported_message(unsupported)] if unsupported else []
    facts = _online_facts(owner, repo, root, read_release_branches, warnings) if owner and repo else {
        "release_pr": None, "per_release_policy": None, "queue": None, "bundle_id": ""}
    policy = facts["per_release_policy"] or file_policy or rules.DEFAULT_POLICY
    policy_source = ("release PR label" if facts["per_release_policy"]
                     else f"version.yml {file_key}" if file_policy else "default (no store.review_policy in version.yml)")
    review = _asc_review_state(root, args.bundle_id or facts["bundle_id"], policy)
    if review is None:
        review_text = "review state not read here (no local App Store Connect credentials or bundle id); the release workflow reads it at deploy time"
        next_release = rules.describe_next_release(policy, None)
    else:
        review_text = (f"{review.get('locked_version')} is {str(review.get('locked_state')).lower()}" if review.get("locked_state")
                       else "no version is waiting for or in review")
        next_release = f"policy {policy}: {review_text} > {review.get('action')} ({review.get('rule')})"
    pre_approved = bool(ios_entry or android_entry)
    approval_text = ("Pre-approved by owner (store.review_policy is in version.yml)" if pre_approved else
                     "store.review_policy is not in version.yml yet: run store-review set auto once to record the owner's pre-approval")
    queue_text = "queue: " + (", ".join(facts["queue"]) if facts["queue"] else "empty" if facts["queue"] is not None else "not read")
    mark_text = (f"release PR #{facts['release_pr']} marked store-review: {facts['per_release_policy']}" if facts["per_release_policy"]
                 else f"release PR #{facts['release_pr']} has no store-review mark" if facts["release_pr"] else "no open release PR")
    return emit({
        "ok": True, "code": "ok", "policy": policy, "policy_source": policy_source, "repo_default": file_policy or rules.DEFAULT_POLICY, "android_policy": android_policy,
        "pre_approved_by_owner": pre_approved, "release_pr": facts["release_pr"], "per_release_policy": facts["per_release_policy"],
        "queue": facts["queue"], "review": review, "next_release": next_release, "warnings": warnings, **_statement_fields(),
        "unsupported_workflows": unsupported,
        "summary": (unsupported_message(unsupported) if is_unsupported
                    else f"{next_release}; Android policy {android_policy}; {mark_text}; {queue_text}. {approval_text}. {rules.INTENT_STATEMENT}"),
        "next": "store-review set <auto|replace|queue|hold> [--platform ios|android] for the repo default; create-pr/update-pr --store-review replace|hold for one release",
    })


# ───────────────────────────── Play wait setting across repos ─────

STORE_DEPLOY_PATH = ".github/config/store-deploy.json"


def _wait_for_review_state(owner: str, repo: str, pat: str) -> str:
    """on | off | first release only | no store-deploy.json or no access | unreadable, from the file on the default branch"""
    try:
        answer = client._request("GET", f"{_API_BASE}/repos/{owner}/{repo}/contents/{STORE_DEPLOY_PATH}", None, pat)
        data = json.loads(base64.b64decode(answer["content"]).decode("utf-8-sig"))
        setting = (data.get("android") or {}).get("wait_for_review")
        return "on" if setting is True else "off" if setting is False else "first release only"
    except GitHubAPIError as error:
        return "no store-deploy.json or no access" if error.status_code == 404 else "unreadable"
    except (KeyError, TypeError, ValueError, AttributeError):
        return "unreadable"


def cmd_store_review_waiting(args) -> int:
    """Read-only: which registered repos hold Play uploads until the production review ends (android.wait_for_review)"""
    repos = ((load_config() or {}).get("github") or {}).get("repos") or []
    states = {}
    for entry in repos:
        owner, repo = entry.get("owner"), entry.get("repo")
        if not (owner and repo):
            continue
        pat = get_github_pat(owner, repo)
        states[f"{owner}/{repo}"] = _wait_for_review_state(owner, repo, pat) if pat else "unreadable"
    waiting = [name for name, state in states.items() if state == "on"]
    unreadable = [name for name, state in states.items() if state == "unreadable"]
    summary = (f"wait_for_review is on in {len(waiting)} of {len(states)} registered repos: {', '.join(waiting) or 'none'}"
               + (f"; not readable: {', '.join(unreadable)}" if unreadable else ""))
    return emit({"ok": True, "code": "ok", "waiting": waiting, "repos": states, "summary": summary,
                 "next": "in one repo: python3 .github/scripts/store_deploy_config.py set android wait_for_review true --apply"})


# ───────────────────────────── release PR mark ─────────────────────────────

def apply_release_label(owner: str, repo: str, pr_number: int, value: str, pat: str) -> dict:
    """Mark the release PR for this release only: label 'store-review: replace|hold'; none removes the marks. Idempotent"""
    wanted = None if value == "none" else f"{rules.POLICY_LABEL_PREFIX}{value}"
    on_pr = get_issue_labels(owner, repo, pr_number, pat)
    for other in ALL_STORE_REVIEW_LABEL_VALUES:
        name = f"{rules.POLICY_LABEL_PREFIX}{other}"
        if name in on_pr and name != wanted:
            remove_issue_label(owner, repo, pr_number, name, pat)
    if wanted is None:
        return {"store_review": "none"}
    if wanted not in client.list_labels(owner, repo, pat):
        # Created on first use; a repo label sync never deletes labels it does not know (skip-delete)
        client._request("POST", f"{_API_BASE}/repos/{owner}/{repo}/labels",
                        {"name": wanted, "color": rules.POLICY_LABEL_COLORS[value],
                         "description": rules.POLICY_LABEL_DESCRIPTIONS[value]}, pat)
    add_issue_labels(owner, repo, pr_number, [wanted], pat)
    return {"store_review": value, "store_review_label": wanted}
