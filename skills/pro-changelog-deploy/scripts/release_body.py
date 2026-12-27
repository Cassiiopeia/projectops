"""PR body update that keeps release notes: shared by changelog-deploy and pro-github update-pr (#2427)

Release PR and branch names come from the target repository (its version.yml), not from the folder the command runs in.
"""
from __future__ import annotations

import re

import release_notes
from common.repo_language import LANGUAGE_KEY_PATTERN
from release_language import BUILT_IN_HEADINGS, NO_LANGUAGE_KEY_LANGUAGE, NO_VERSION_YML_LANGUAGE
from release_tools import merge_release_notes

DEFAULT_HEAD_BRANCH, DEFAULT_BASE_BRANCH = "develop", "main"
# a list item that is not a task list box; an indented line continues the item above; ### and deeper group items
_ITEM_LINE_RE = re.compile(r"^\s*(?:[*+-]|\d+\.)\s+(?!\[[ xX]\])\S")
_GROUP_OR_CONTINUED_LINE_RE = re.compile(r"^(?:\s+\S|#{3,}\s+\S)")


def parse_head_and_base(version_text: str) -> tuple[str | None, str | None]:
    """(development branch, default branch) written in version.yml; None for a key that is not there"""
    def _find(key):
        matched = re.search(rf"^\s*{key}\s*:\s*[\"']?([A-Za-z0-9._/-]+)", version_text, re.MULTILINE)
        return matched.group(1) if matched else None

    return _find("development_branch") or _find("deploy_branch"), _find("default_branch")


def is_release_pull(detail: dict, version_text: str | None) -> bool:
    """Our notes block in the body, or (projectops repo) development branch into the default branch"""
    if release_notes.has_marker(detail.get("body")):
        return True
    if version_text is None:
        return False
    head, base = parse_head_and_base(version_text)
    # get_pull_detail gives head and base as branch names
    return detail.get("head") == (head or DEFAULT_HEAD_BRANCH) and detail.get("base") == (base or DEFAULT_BASE_BRANCH)


def is_items_only(text: str) -> bool:
    """Notes written as list items with no title, the shape the notes guide asks for"""
    lines = [line for line in release_notes.without_translations(text).splitlines() if line.strip()]
    return (bool(lines) and bool(_ITEM_LINE_RE.match(lines[0]))
            and all(_ITEM_LINE_RE.match(line) or _GROUP_OR_CONTINUED_LINE_RE.match(line) for line in lines))


def is_edited_outside_notes(body: str, current: str) -> bool:
    """A whole body (our block and text around it) whose outside text is not the current one"""
    if release_notes.read_ours(body) is None:
        return False
    outside = release_notes._outside_ours(release_notes.without_translations(body))
    return bool(outside) and outside != release_notes._outside_ours(release_notes.without_translations(current))


def _notes_language(version_text: str | None) -> str:
    if version_text is None:
        return NO_VERSION_YML_LANGUAGE
    matched = LANGUAGE_KEY_PATTERN.search(version_text)
    if not matched:
        return NO_LANGUAGE_KEY_LANGUAGE
    code = re.split(r"[-_]", matched.group(1))[0].lower()
    return code if code in BUILT_IN_HEADINGS else NO_VERSION_YML_LANGUAGE


def prepare_update_body(body: str, read_pull, read_version_text, *, is_body_replaced: bool,
                        does_merge_any_pull: bool) -> str:
    """Body to send: notes go into our block of the current body; other text must not wipe a release PR

    read_pull() > PR detail, read_version_text() > target version.yml or None. Raises NotesRefused.
    is_body_replaced: the owner asked for the whole body, so it goes out as written.
    does_merge_any_pull: merge notes even when the PR is not a release PR (the release skill's own update-pr).
    """
    if is_body_replaced:
        return body
    has_notes = release_notes.has_marker(body) or release_notes.read(body) is not None
    detail, version_text = read_pull(), read_version_text()
    is_release = is_release_pull(detail, version_text)
    current = detail.get("body") or ""
    is_notes = has_notes or (is_release and is_items_only(body))
    if is_notes and (is_release or does_merge_any_pull or release_notes.has_marker(body)):
        # Only the notes are taken from a draft, so an edit around them would be lost without a word
        if is_edited_outside_notes(body, current):
            raise release_notes.NotesRefused(
                "release_body_overwrite",
                "the text outside the release notes block differs from the current body and would be dropped",
                "send the notes only; add --replace-body when the whole body should become this text")
        return merge_release_notes(current, body, _notes_language(version_text))
    if is_release and current.strip():
        raise release_notes.NotesRefused(
            "release_body_overwrite",
            "this is a release PR and the new text has no release notes, so it would replace the whole body",
            "put the notes under a '## Release notes' title and run again; "
            "add --replace-body only when the owner wants the whole body replaced")
    return body
