"""Shipped release workflow: trigger, fork guard (#1524) and release notes parsing."""
import importlib.util
import json
import sys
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


def test_bump_brought_back_to_the_default_branch_does_not_skip_the_release_pull_request():
    copies = [path for path in _workflow_files() if path.name == "PROJECT-COMMON-VERSION-CONTROL.yaml"]
    assert copies
    for path in copies:
        text = path.read_text(encoding="utf-8")
        amend_at = text.index("sed 's/\\[skip ci\\]/[flow-back]/'")
        assert text.index('git cherry-pick -x "$BUMP_SHA"') < amend_at < text.index('git push origin "HEAD:$REPO_DEFAULT"'), path


def test_npm_publish_never_ends_green_without_publishing_on_cancelled_ci():
    workflow = ROOT / ".github" / "workflows" / "PROJECT-TEMPLATE-NPM-PUBLISH.yaml"
    assert "passed=false" not in workflow.read_text(encoding="utf-8")


def test_npm_publish_checks_out_the_gated_commit_and_never_moves_latest_back():
    text = (ROOT / ".github" / "workflows" / "PROJECT-TEMPLATE-NPM-PUBLISH.yaml").read_text(encoding="utf-8")
    publish_job = text[text.index("\n  publish-npm:"):text.index("\n  github-release:")]
    assert "ref: ${{ github.sha }}" in publish_job
    assert "&& 'latest' || 'previous'" in publish_job


def test_every_message_catalog_checkout_has_a_fallback_to_the_running_ref():
    # The pull request that installs the template has no catalog on the default branch
    loading = 0
    for path in _workflow_files():
        names = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
        first = names.count("- name: Check out the message catalog")
        assert names.count("- name: Check out the message catalog from this ref") == first, path
        loading += first
    assert loading


def _changelog_manager():
    scripts = ROOT / ".github" / "scripts"
    spec = importlib.util.spec_from_file_location("changelog_manager_under_test", scripts / "changelog_manager.py")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(scripts))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(scripts))
    return module


def test_release_notes_keep_every_line_of_the_pull_request_body():
    manager = _changelog_manager()
    long_line = "Delete `your own <message>` by asking. " + "It is deleted on this computer only. " * 4
    cases = {
        # Bold headings over flat bullets, a long first line with a code span
        f"## Summary by CodeRabbit\n\n## Release notes\n\n**New `config <name>` features**\n- {long_line}\n- short\n":
            [("New `config <name>` features", [long_line.strip(), "short"])],
        # A heading with no items, a backtick without its pair, a wrapped line
        "**Only a title**\n\n**Fixes**\n- an open ` quote <b>x</b>\n  goes on ` here\n":
            [("Only a title", []), ("Fixes", ["an open ` quote x goes on ` here"])],
        # CodeRabbit nested bullets, and bullets with no heading
        "* **Chores**\n  * one\n": [("Chores", ["one"])],
        "- one\n- two\n": [("", ["one", "two"])],
    }
    for body, expected in cases.items():
        parsed = manager._parse_summary_markdown(body)
        assert [(group["title"], group["items"]) for group in parsed.values()] == expected, body
        assert manager._missing_note_lines(body, parsed) == []
    assert manager._missing_note_lines("- kept\n- lost\n", {"a": {"title": "", "items": ["kept"]}}) == ["lost"]


def test_no_release_outlet_shows_the_block_marker(tmp_path, monkeypatch, capsys):
    manager = _changelog_manager()
    raw = "## Summary by CodeRabbit\n\n## Release notes\n* fixed the Summary by CodeRabbit parser\n* two\n"
    bullets = ["fixed the Summary by CodeRabbit parser", "two"]
    # An older parser saved each bullet as a title without items; a failed one left only the raw text
    stored = {
        "1.0.0": {"a": {"title": bullets[0], "items": []}, "b": {"title": bullets[1], "items": []}},
        "1.0.1": {},
    }
    releases = [{"version": version, "raw_summary": raw, "parsed_changes": parsed, "date": "2026-01-01"}
                for version, parsed in stored.items()]
    monkeypatch.chdir(tmp_path)
    (tmp_path / "CHANGELOG.json").write_text(
        json.dumps({"metadata": {"currentVersion": "1.0.1"}, "releases": releases}), encoding="utf-8")
    body = tmp_path / "body.md"
    body.write_text(raw, encoding="utf-8")
    assert manager.cmd_generate_md() == 0
    capsys.readouterr()
    outputs = [(tmp_path / "CHANGELOG.md").read_text(encoding="utf-8"), manager.read_release_summary(str(body))]
    for version in stored:
        for is_for_store in (False, True):
            assert manager.cmd_export_release_notes(version, None, is_for_store) == 0
            outputs.append(capsys.readouterr().out)
    for output in outputs:
        assert "## Summary by CodeRabbit" not in output and "## Release notes" not in output, output
        assert "**fixed" not in output and "fixed the Summary by CodeRabbit parser" in output, output
