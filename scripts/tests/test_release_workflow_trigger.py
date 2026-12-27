"""Shipped release workflow: trigger, fork guard (#1524) and release notes parsing."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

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
    outputs = [(tmp_path / "CHANGELOG.md").read_text(encoding="utf-8"), manager.read_release_summary(str(body), is_for_app_users=True)]
    for version in stored:
        for is_for_store in (False, True):
            assert manager.cmd_export_release_notes(version, None, is_for_store) == 0
            outputs.append(capsys.readouterr().out)
    for output in outputs:
        assert "## Summary by CodeRabbit" not in output and "## Release notes" not in output, output
        assert "**fixed" not in output and "fixed the Summary by CodeRabbit parser" in output, output


def test_release_notes_block_holds_whatever_else_is_in_the_body():
    notes = _changelog_manager().release_notes
    ours = notes.block("* **Fixes**\n  * a `set <name>` command", "Release notes")
    rabbit = ("<!-- This is an auto-generated comment: release notes by coderabbit.ai -->\n\n## Summary by CodeRabbit\n\n"
              "<!-- coderabbit-ai-generated:v1 -->\n* bot line\n<!-- end of auto-generated comment: release notes by coderabbit.ai -->")
    person = "A person's words about CodeRabbit"
    # the bot before or after ours, the bot rewriting its block, a second run
    for body in (f"{person}\n\n{ours}\n\n{rabbit}", f"{rabbit}\n\n{person}\n\n{ours}", ours):
        assert notes.read(body)[0] == "projectops", body
        again = notes.upsert(body, ours)
        assert again.strip() == body.strip() and notes.upsert(again, ours) == again
    assert notes.read(rabbit)[0] == "coderabbit"
    assert notes.read(rabbit.replace("<!-- coderabbit-ai-generated:v1 -->\n", ""))[0] == "projectops-older"
    # an opening without its close must not swallow what follows it
    broken = f"{notes.BLOCK_OPEN}\n{person}\n\n{ours}\n"
    assert notes.upsert(broken, ours) == broken and person not in notes.read(broken)[1]
    assert notes.read(notes.BLOCK_OPEN + "\nhalf") is None
    # two copies of ours become one; CRLF reads the same
    assert notes.upsert(f"{ours}\n{ours}", ours).count(notes.BLOCK_CLOSE) == 1
    assert notes.read(ours.replace("\n", "\r\n"))[0] == "projectops"
    # other tools' shapes
    for source, body in (
        ("github", "## What's Changed\n* fix login by @a in https://github.com/o/r/pull/1\n\n**Full Changelog**: https://x/compare/a...b"),
        ("release-please", ":robot: I have created a release *beep*\n---\n\n## 1.0.0\n\n### Bug Fixes\n\n* fix login ([1f0ad40](https://x/commit/1f0ad40))\n\n---\nThis PR was generated with Release Please."),
        ("changesets", "This PR was opened by the Changesets release action.\n\n# Releases\n## pkg@1.0.0\n\n- fix login"),
        ("person", "## Why\nrefactor\n\n## Release notes\n- fix login\n\n## Internal\nsecret plan"),
    ):
        found = notes.read(body)
        public = notes.public_notes(found[1], should_drop_links=True)
        assert found[0] == source and "fix login" in public, (source, found)
        assert "http" not in public and "@a" not in public and "secret" not in public, public
    assert notes.read("Only an internal explanation") is None
    public = notes.public_notes("* \U0001f389 CodeRabbit \uc5f0\ub3d9 fix <img src=x> [more](https://x) `a < b` `@types/node`\n* https://x/y\n* @someone",
                                should_drop_links=True)
    assert public == "* \U0001f389 CodeRabbit \uc5f0\ub3d9 fix  more `a < b` `@types/node`"
    for bad, code in (("", "empty_notes"), (notes.BLOCK_OPEN + "\n" + notes.BLOCK_CLOSE, "empty_notes"),
                      (notes.BLOCK_OPEN + "\n* x", "broken_marker"), ("x" * 30001, "notes_too_long")):
        with pytest.raises(notes.NotesRefused) as refused:
            notes.block(bad, "Release notes")
        assert refused.value.code == code and refused.value.next_step


def test_links_stay_in_the_repository_and_leave_on_the_way_to_app_users(tmp_path, monkeypatch):
    manager = _changelog_manager()
    typed = "* see [guide](https://x/guide) <https://x/auto> by @someone"
    ours = manager.release_notes.block(typed, "Release notes")
    generated = "## What's Changed\n* fix login by @a in https://github.com/o/r/pull/1"
    assert manager._note_lines(ours) == [typed]
    assert manager._note_lines(generated) == ["* fix login"]
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("INPUT_WHATS_NEW_OVERRIDE", raising=False)
    (tmp_path / "CHANGELOG.json").write_text(json.dumps({"releases": [{"version": "1.0.0", "parsed_changes": {
        "a": {"title": "Fix", "items": ["see [guide](https://x/guide) @someone"]}}}]}), encoding="utf-8")
    for arguments, has_link in (({"is_for_repository": True}, True), ({}, False), ({"is_for_store": True}, False)):
        out = tmp_path / "notes.txt"
        assert manager.cmd_export_release_notes("1.0.0", str(out), **arguments) == 0
        text = out.read_text(encoding="utf-8")
        assert "guide" in text and ("https://x/guide" in text) == has_link and ("@someone" in text) == has_link


def test_translations_without_a_closing_marker_stay_out_of_the_notes():
    manager = _changelog_manager()
    opening = "<!-- projectops:store-notes -->\n<details><summary>Store release notes (translations)</summary>\n\n"
    english = "**en-US**\n- English line\n"
    later = manager.release_notes.block("* after", "Release notes")
    for body in ("* note\n\n" + opening + english + "\n</details>\n",
                 "* note\n\n" + opening + english,
                 "* note\n\n" + opening + english + "\n</details>\n\n<!-- /projectops:store-notes -->"):
        rest, translations = manager.extract_store_notes(body)
        assert rest.strip() == "* note" and translations == {"en-US": "- English line"}, (body, rest, translations)
    rest, _ = manager.extract_store_notes(opening + english + "\n" + later)
    assert manager._note_lines(rest) == ["* after"]


def test_release_notes_survive_a_write_that_got_overwritten():
    notes = _changelog_manager().release_notes
    ours = notes.block("* one", "Release notes")
    store = {"body": "person", "writes": 0}

    def write(body):
        store["writes"] += 1
        # someone else saves their own text over the first write
        store["body"] = "person\n\nbot" if store["writes"] == 1 else body

    assert notes.write_and_verify(lambda: store["body"], write, ours) and store["writes"] == 2
    assert "bot" in store["body"] and notes.read_ours(store["body"])
    assert notes.write_and_verify(lambda: "person", lambda body: None, ours) is False


# get_pull_detail flattens head and base to branch names: the body guard must read that shape (#2439)
def test_body_guard_reads_the_pull_request_detail_as_the_client_returns_it(monkeypatch):
    from common.github_rest import pulls

    raw = {"number": 1, "state": "open", "html_url": "u", "body": "person",
           "head": {"ref": "develop", "sha": "a"}, "base": {"ref": "main", "sha": "b"}}
    monkeypatch.setattr(pulls.client, "_request", lambda *a, **k: raw)
    notes = _changelog_manager().release_notes
    monkeypatch.setitem(sys.modules, "release_notes", notes)
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "skills/pro-changelog-deploy/scripts"))
    import release_body

    merged = release_body.prepare_update_body(
        "* one", lambda: pulls.get_pull_detail("o", "r", 1, "t"), lambda: 'default_branch: "main"',
        is_body_replaced=False, does_merge_any_pull=False)
    assert "person" in merged and "* one" in merged
