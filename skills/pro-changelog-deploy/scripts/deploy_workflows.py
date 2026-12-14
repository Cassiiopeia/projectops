"""Installed workflows that run when the deploy branch is pushed, and whether the release workflow targets that branch.

Read from the repo's own .github/workflows (local files only), so the answer matches what GitHub will run.
"""
from __future__ import annotations

from pathlib import Path

from common.workflow_scan import list_workflow_files, read_text, read_triggers, read_workflow_name, runs_on_push_to
from release_context import STORE_WORKFLOW_KEYWORDS

# File name keywords of the release PR workflow (version finalize, notes, automerge). AUTO-CHANGELOG-CONTROL is
# its earlier file name, still installed in repos that have not run the update, and it automerges the same way
RELEASE_WORKFLOW_KEYWORDS = ("RELEASE-CHANGELOG", "AUTO-CHANGELOG-CONTROL")
# Events the release workflow listens on; their branch filter is the release PR base
_RELEASE_PR_EVENTS = ("pull_request_target", "pull_request")


def list_deploy_push_workflows(project_root: Path, branch: str) -> list[dict]:
    """Workflows a push to this branch starts: file, name, store (leads to app store upload), can_dispatch (manual run)"""
    found = []
    for path in list_workflow_files(project_root):
        text = read_text(path)
        triggers = read_triggers(text)
        if not runs_on_push_to(triggers, branch):
            continue
        upper = path.name.upper()
        found.append({
            "file": path.name,
            "name": read_workflow_name(text),
            "is_store": any(keyword in upper for keyword in STORE_WORKFLOW_KEYWORDS),
            "can_dispatch": "workflow_dispatch" in triggers,
        })
    return found


def does_release_workflow_target(project_root: Path, branch: str) -> bool | None:
    """Whether the installed release workflow runs for PRs into this branch. None when it is not installed"""
    release_files = [path for path in list_workflow_files(project_root)
                     if any(keyword in path.name.upper() for keyword in RELEASE_WORKFLOW_KEYWORDS)]
    if not release_files:
        return None
    for path in release_files:
        triggers = read_triggers(read_text(path))
        for event in _RELEASE_PR_EVENTS:
            branches = (triggers.get(event) or {}).get("branches")
            if event in triggers and (branches is None or branch in branches):
                return True
    return False
