"""Shipped release workflow: trigger and fork guard (#1524)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_DIRECTORIES = (
    ROOT / ".github" / "workflows",
    ROOT / ".github" / "workflows" / "project-types",
)
RELEASE_WORKFLOW_NAME = "PROJECT-COMMON-RELEASE-CHANGELOG.yaml"
FORK_GUARD = "github.event.pull_request.head.repo.full_name == github.repository"


def _workflow_files():
    return [path for directory in WORKFLOW_DIRECTORIES for path in directory.rglob("*.y*ml")]


def test_no_workflow_triggers_on_pull_request_target():
    # Public repositories block this event by default: startup_failure with no jobs.
    offending = [
        str(path.relative_to(ROOT))
        for path in _workflow_files()
        if any(line.strip().startswith("pull_request_target:")
               for line in path.read_text(encoding="utf-8").splitlines())
    ]
    assert offending == []


def test_release_entry_job_skips_pull_requests_from_other_repositories():
    copies = [path for path in _workflow_files() if path.name == RELEASE_WORKFLOW_NAME]
    assert copies
    for path in copies:
        assert FORK_GUARD in path.read_text(encoding="utf-8"), path
