"""Release helpers: put release notes in the block, check the branch pair, sync base (#945).

Gathers in one place what the agent typed by hand on every deploy (marker block, base merge,
checking the branch pair is right).
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import release_notes
from common.emit import emit
from deploy_workflows import does_release_workflow_target, list_deploy_push_workflows
from release_language import BUILT_IN_HEADINGS, load_headings, resolve_notes_language

def read_repo_language(project_root: Path) -> str:
    """version.yml options.language > note language (canonical: release_language — same rule as workflow i18n, #977)"""
    return resolve_notes_language(project_root, load_headings(project_root))[0]


def _heading(language: str) -> str:
    return (BUILT_IN_HEADINGS.get(language) or BUILT_IN_HEADINGS["en"])["heading"]


def wrap_release_notes(body: str, language: str = "ko") -> tuple[str, bool]:
    """(body, whether changed): the draft as our release-notes block, translations kept after it.

    Markers are never typed by the caller. Raises release_notes.NotesRefused for input with no notes in it.
    """
    if not body.strip() or release_notes.read(body) == ("projectops", release_notes.read_ours(body)):
        return body, False
    return merge_release_notes("", body, language), True


def merge_release_notes(current_body: str, draft: str, language: str = "ko") -> str:
    """The draft's notes and translations put into the body as it is now; everything else there stays"""
    if release_notes.differing_blocks(current_body):
        raise release_notes.NotesRefused("duplicate_marker", "the PR body has two different release-notes blocks",
                                         "remove the wrong block on GitHub, then run the same command again")
    merged = release_notes.upsert(release_notes.without_translations(current_body),
                                  release_notes.block(draft, _heading(language)))
    translations = release_notes.translations(draft) or release_notes.translations(current_body)
    return merged.rstrip() + "\n" + ("\n" + translations + "\n" if translations else "")


def outdated_workflow_note(project_root: Path) -> str | None:
    """One line when the installed release workflow still empties bodies (it predates release_notes.py). Never blocks"""
    for path in sorted((project_root / ".github" / "workflows").glob("*RELEASE-CHANGELOG*.y*ml")):
        if "release_notes.py" not in path.read_text(encoding="utf-8", errors="replace"):
            return "the release workflow is older than this skill: update the templates (npx projectops --mode workflows)"
    return None


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120)


def _ref_exists(root: Path, ref: str) -> bool:
    return _git(root, "rev-parse", "--verify", "--quiet", ref).returncode == 0


def _commit_count(root: Path, exclude: str, include: str) -> int | None:
    done = _git(root, "rev-list", "--count", f"{exclude}..{include}")
    return int(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip().isdigit() else None


# Maximum time branches_check waits for fetch (so detect does not hang on a slow network)
_FETCH_TIMEOUT_SECONDS = 30


def _fetch_origin(root: Path) -> str | None:
    """git fetch origin (updates remote-tracking refs only). None on success, reason on failure"""
    try:
        done = subprocess.run(["git", "-C", str(root), "fetch", "--quiet", "origin"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=_FETCH_TIMEOUT_SECONDS)
    except (subprocess.TimeoutExpired, OSError) as error:
        return type(error).__name__
    return None if done.returncode == 0 else (done.stderr.strip().splitlines() or ["fetch failed"])[0][:200]


def branches_check(project_root: Path, head: str, base: str) -> dict:
    """Whether the configured head/base pair actually has a difference to release. Based on origin/* tracking refs after fetch (#1176)"""
    head_ref, base_ref = f"origin/{head}", f"origin/{base}"
    fetch_error = _fetch_origin(project_root)
    # Continue on failure: count with local refs and warn they may be stale
    stale_note = "" if fetch_error is None else f" (git fetch failed: {fetch_error}; counts come from local refs and may be stale)"
    out = {"fetched": fetch_error is None, "head_exists": _ref_exists(project_root, head_ref),
           "base_exists": _ref_exists(project_root, base_ref),
           "ahead_count": None, "behind_count": None, "warning": None}
    if not (out["head_exists"] and out["base_exists"]):
        missing = [r for r, ok in ((head_ref, out["head_exists"]), (base_ref, out["base_exists"])) if not ok]
        out["warning"] = f"{', '.join(missing)} not found. Check the development/default branches in version.yml{stale_note}"
        return out
    out["ahead_count"] = _commit_count(project_root, base_ref, head_ref)
    out["behind_count"] = _commit_count(project_root, head_ref, base_ref)
    if out["ahead_count"] == 0:
        out["warning"] = (f"{head_ref} has no commits ahead of {base_ref}; there may be nothing to release, or "
                          f"the branch pair may be wrong (confirm this repo's real release flow with the user){stale_note}")
    elif stale_note:
        out["warning"] = stale_note.strip(" ()")
    return out


# Deploy branch name in deploy-branch repos (development on the default branch, deploys via PR to this branch)
DEPLOY_BRANCH_NAME = "deploy"
_DEPLOY_TRIGGER_RE = re.compile(r"^\s+deploy_trigger_branch\s*:\s*[\"']?([A-Za-z0-9._/-]+)", re.MULTILINE)


def read_deploy_trigger_branch(project_root: Path) -> str | None:
    """version.yml options.deploy_trigger_branch (#1114). None if absent"""
    try:
        text = (project_root / "version.yml").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = _DEPLOY_TRIGGER_RE.search(text)
    return m.group(1) if m else None


def has_workflow_triggered_by_branch(project_root: Path, branch: str) -> bool:
    """Whether any workflow lists the branch under branches: (inline list or block list item)"""
    name = re.escape(branch)
    inline_re = re.compile(rf"^\s*branches\s*:\s*\[[^\]\n]*(?<![\w./-]){name}(?![\w./-])", re.MULTILINE)
    block_re = re.compile(rf"^\s*branches\s*:\s*\n(?:\s*-\s*[^\n]*\n)*?\s*-\s*[\"']?{name}[\"']?\s*(?:#[^\n]*)?$", re.MULTILINE)
    workflows_dir = project_root / ".github" / "workflows"
    if not workflows_dir.is_dir():
        return False
    for path in sorted(workflows_dir.glob("*.y*ml")):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if inline_re.search(text) or block_re.search(text):
            return True
    return False


def detect_release_shape(project_root: Path, branches: dict, check: dict) -> dict:
    """Release layout: standard (development > default) | deploy_branch (default > deploy, #970) | three_tier (development > default > deploy, #1114)

    Deploy-branch layout if there is no separate development branch (not on origin, or the same as the default branch)
    and the deploy branch is on origin. Three tiers if a separate development branch exists and the deploy branch is on origin too.
    Deploy branch: deploy_trigger_branch, else deploy only when a workflow is triggered by it (a leftover deploy branch is not a tier)
    """
    configured_trigger = read_deploy_trigger_branch(project_root)
    trigger = configured_trigger or DEPLOY_BRANCH_NAME
    is_development_on_default = branches["head"] == branches["base"]
    is_deploy_branch_shape = (trigger not in (branches["head"], branches["base"])
                              and (not check.get("head_exists") or is_development_on_default)
                              and _ref_exists(project_root, f"origin/{trigger}"))
    if is_deploy_branch_shape:
        return _deploy_branch_shape(project_root, branches, trigger)
    is_trigger_in_use = configured_trigger is not None or has_workflow_triggered_by_branch(project_root, trigger)
    is_three_tier_shape = (check.get("head_exists")
                           and is_trigger_in_use
                           and trigger not in (branches["head"], branches["base"])
                           and _ref_exists(project_root, f"origin/{trigger}"))
    if is_three_tier_shape:
        return _three_tier_shape(project_root, branches, trigger)
    return {"release_shape": "standard"}


def _deploy_push_facts(project_root: Path, deploy_branch: str) -> dict:
    """What a push to the deploy branch runs (installed workflows) + whether the release PR into it automerges"""
    workflows = list_deploy_push_workflows(project_root, deploy_branch)
    return {
        "deploy_push_workflows": workflows,
        "deploy_push_summary": (f"a push to {deploy_branch} runs {len(workflows)} workflow(s): "
                                + ", ".join(w["file"] for w in workflows)) if workflows else
                               f"no installed workflow runs on a push to {deploy_branch} (deploys need a manual run)",
    }


def _deploy_branch_shape(project_root: Path, branches: dict, deploy_branch: str) -> dict:
    # Development happens on the default branch; the release PR is default > deploy
    head = branches["base"] if branches["base"] != deploy_branch else "main"
    is_automerge = does_release_workflow_target(project_root, deploy_branch) is True
    merge_step = (f"Step 7: deploy-status --pr N --base {deploy_branch} (the installed release workflow targets "
                  f"{deploy_branch}, so it automerges as usual)" if is_automerge else
                  f"Step 7: deploy-status --pr N --base {deploy_branch} (no release workflow targets {deploy_branch}, "
                  "so no automerge: manual_merge_needed tells you to merge)")
    return {
        "release_shape": "deploy_branch",
        "release_branches": {"head": head, "base": deploy_branch},
        "release_automerge": is_automerge,
        **_deploy_push_facts(project_root, deploy_branch),
        "release_steps": [
            f"follow the deploy mode steps as written with HEAD_BRANCH={head}, BASE_BRANCH={deploy_branch} "
            f"(do not use {branches['head']} as a separate head)",
            f"Step 1-1: sync-base --head {head} --base {deploy_branch}",
            f"Step 6: create-pr ... {head} {deploy_branch} (release notes in the body)",
            merge_step,
            "the merge pushes to the deploy branch: tell the user which deploy_push_workflows will run "
            "(store ones upload in store_only mode unless the repo variable says otherwise)",
            "if the merged head commit message contains [skip ci], GitHub skips those push-triggered workflows: "
            f"say so and start them by hand (actions dispatch ... --ref {deploy_branch})",
            "confirm the pair once with the user (without version.yml, record it in the per-repo config)",
        ],
    }


def _three_tier_shape(project_root: Path, branches: dict, trigger: str) -> dict:
    # The release PR (version finalize, notes) stays development > default; deploying runs separately as default > deploy branch
    head, base = branches["head"], branches["base"]
    facts = _deploy_push_facts(project_root, trigger)
    shape = {
        "release_shape": "three_tier",
        "release_branches": {"head": head, "base": base},
        "promote_branches": {"head": base, "base": trigger},
        **facts,
    }
    # Deploy workflows that also list the default branch run on the release merge itself.
    # PROJECT-COMMON-* are repo helpers (label sync, ...), not deploys.
    deploy_files = [w["file"] for w in facts["deploy_push_workflows"] if not w["file"].upper().startswith("PROJECT-COMMON-")]
    on_base = {w["file"] for w in list_deploy_push_workflows(project_root, base)}
    release_merge_deploys = [name for name in deploy_files if name in on_base]
    if release_merge_deploys:
        promote_only = [name for name in deploy_files if name not in on_base]
        return {**shape, "release_merge_deploys": release_merge_deploys, "release_steps": [
            f"run the normal deploy steps with HEAD_BRANCH={head}, BASE_BRANCH={base}: merging this release PR IS a deploy, "
            f"because these workflows also run on a push to {base}: {', '.join(release_merge_deploys)}. "
            "Say so before opening the PR; app store repos need an explicit deploy request",
            (f"only on a push to {trigger}: {', '.join(promote_only)}. For those, ask the user before promoting "
             f"{base} > {trigger} (create-pr ... {base} {trigger}; it never automerges). The workflows above run again then"
             if promote_only else
             f"do not promote {base} > {trigger} to deploy: it would deploy a second time. Promote only if the user asks for it"),
            f"after the merge, check that those runs started on {base}; if the pushed head commit carries [skip ci] "
            f"GitHub skips them, so start them by hand (actions dispatch ... --ref {base})",
        ]}
    return {
        **shape,
        "release_steps": [
            f"run the normal deploy steps with HEAD_BRANCH={head}, BASE_BRANCH={base}: this release PR finalizes the version and notes, it does not deploy",
            f"after it merges, the deploy workflows run only when {base} reaches {trigger}: "
            f"create-pr ... {base} {trigger} (no release workflow runs on it, so it never automerges: merge it after the user confirms)",
            f"ask the user before promoting {base} > {trigger}; app store repos need an explicit deploy request "
            "(deploy_push_workflows lists what that push runs)",
            f"before the push, read the head commit message of origin/{base}: the version bot commit ends with [skip ci], "
            "and GitHub skips every push-triggered workflow when the pushed head carries that marker. If it does, tell the user, "
            f"and after the push start the deploy workflows by hand (actions dispatch ... --ref {trigger}) instead of waiting for a run that never comes",
        ],
    }


def cmd_sync_base(args) -> int:
    """Reverse merge base > head before deploy: fetch > check difference > merge. Stops on conflict without reverting."""
    root = Path(args.project_root).resolve() if args.project_root else Path.cwd()
    current = _git(root, "branch", "--show-current").stdout.strip()
    if current != args.head:
        return emit({"ok": False, "code": "wrong_branch", "current": current, "expected": args.head,
                     "error": "the current branch is not the release head (another session may have switched it)",
                     "next": "do not switch branches on your own; tell the user"})
    fetched = _git(root, "fetch", "origin")
    if fetched.returncode != 0:
        return emit({"ok": False, "code": "fetch_failed", "error": fetched.stderr.strip()[:300], "next": None})
    behind = _git(root, "log", "--oneline", f"origin/{args.head}..origin/{args.base}").stdout.strip().splitlines()
    if not behind:
        return emit({"ok": True, "code": "in_sync", "behind": [], "summary": f"origin/{args.base} is already included",
                     "next": "continue the deploy steps"})
    merged = _git(root, "merge", "--no-edit", f"origin/{args.base}")
    if merged.returncode == 0:
        return emit({"ok": True, "code": "merged", "behind": behind[:20],
                     "summary": f"merged {len(behind)} commit(s) from origin/{args.base}", "next": "push, then continue the deploy steps"})
    conflicted = _git(root, "diff", "--name-only", "--diff-filter=U").stdout.split()
    if not conflicted:
        # Failure with no conflicting files is not a conflict but another cause (no commit author, hooks, dirty worktree etc.)
        return emit({"ok": False, "code": "merge_failed", "behind": behind[:20],
                     "error": (merged.stderr or merged.stdout).strip()[:400],
                     "next": "read the cause and fix it (git config user.name/email, overlapping uncommitted changes, ...). It is not a conflict, so there is nothing to abort"})
    return emit({"ok": False, "code": "merge_conflict", "conflicted_files": conflicted[:30], "behind": behind[:20],
                 "error": "merge conflict", "next": "resolve the conflict keeping both sides' intent, or decide with the user (do not merge --abort or reset on your own)"})


# Commits the release pipeline writes itself: never something a person meant to ship
_BOOKKEEPING_SUBJECT = re.compile(r"\[skip ci\]|version management", re.IGNORECASE)
_ISSUE_REFERENCE = re.compile(r"(?:issues/|#)(\d+)")
_LISTED_COMMITS = 30


def _commits(root: Path, revision: str) -> list[dict]:
    """Non-merge commits of a revision range, newest first, with the issues their message names"""
    log = _git(root, "log", "--no-merges", "--format=%h%x09%s%x09%b%x00", revision).stdout
    commits = []
    for entry in log.split("\x00"):
        parts = entry.strip().split("\t", 2)
        if len(parts) < 2 or _BOOKKEEPING_SUBJECT.search(parts[1]):
            continue
        issues = sorted({int(number) for number in _ISSUE_REFERENCE.findall(entry)})
        commits.append({"commit": parts[0], "subject": parts[1][:120], "issues": issues})
    return commits


def _is_released(root: Path, commit: str, released: str) -> bool:
    return _git(root, "merge-base", "--is-ancestor", commit, released).returncode == 0


def _missing_requirement(root: Path, requirement: str, released: str, waiting: list[dict]) -> str | None:
    """Why an issue number or commit SHA that had to ship is not in the release; None when it is"""
    number = requirement.lstrip("#")
    if number.isdigit():
        left = [c["commit"] for c in waiting if int(number) in c["issues"]]
        if left:
            return f"#{number}: commits {', '.join(left)} are not in the release"
        named = [c for c in _commits(root, released) if int(number) in c["issues"]]
        return None if named else f"#{number}: no commit of the release names it"
    return None if _is_released(root, requirement, released) else f"{requirement}: not an ancestor of the release"


def cmd_release_check(args) -> int:
    """After a release merged: what stayed on the head branch, and whether everything required is in the base"""
    root = Path(args.project_root).resolve() if args.project_root else Path.cwd()
    error = _fetch_origin(root)
    if error:
        return emit({"ok": False, "code": "fetch_failed", "error": error, "next": None})
    released, head = f"origin/{args.base}", f"origin/{args.head}"
    if not (_ref_exists(root, released) and _ref_exists(root, head)):
        return emit({"ok": False, "code": "branch_not_found", "error": f"{released} or {head} does not exist", "next": None})
    waiting = _commits(root, f"{released}..{head}")
    requirements = [item.strip() for item in (args.require or "").split(",") if item.strip()]
    missing = [reason for reason in (_missing_requirement(root, item, released, waiting) for item in requirements) if reason]
    result = {"released": released, "not_in_release": waiting[:_LISTED_COMMITS], "not_in_release_count": len(waiting),
              "not_in_release_issues": sorted({n for c in waiting for n in c["issues"]}), "missing": missing}
    if missing:
        return emit({"ok": False, "code": "required_missing", "error": "; ".join(missing), **result,
                     "next": "do not report these as released: release them next, and tell the user"})
    return emit({"ok": True, "code": "released" if not waiting else "commits_left", **result,
                 "summary": f"{len(waiting)} commit(s) on {head} are not in this release",
                 "next": "report them as 'not in this release'" if waiting else "continue with the issue reports"})
