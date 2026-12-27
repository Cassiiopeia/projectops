#!/usr/bin/env python3
"""Release notes in a release PR body: our block, the other tools' shapes, and what may leave the repository.

The workflow, the changelog scripts and the deploy skill all go through this file
(skills/pro-changelog-deploy/scripts/release_notes.py is a generated copy, sync_extras.py).
Only the standard library: it runs in any repository and in any skill install.

Commands
  detect  --body-file F                      > which source the body has (JSON)
  publish --repo o/r --pr N --notes-file F   > put or replace our block in the PR body (GITHUB_TOKEN / GH_TOKEN)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

# Notes these tools generate by themselves: their links and authors are noise, nobody chose to write them
GENERATED_BY_OTHER_TOOLS = frozenset({"release-please", "changesets", "github"})
# Sources written as release notes on purpose: the only ones a version without a CHANGELOG entry may ship
WRITTEN_AS_NOTES = frozenset({"projectops", "projectops-older", "coderabbit"})
# Seconds before each retry of a GitHub call that failed for a passing reason
RETRY_DELAY_SECONDS = (2, 4)

# ------------------------------- Our block ---------------------------------------

# "Summary by CodeRabbit" stays inside the comment: older release workflows empty a body without that text
BLOCK_OPEN = "<!-- projectops:release-notes v1 (Summary by CodeRabbit: kept for older workflows) -->"
BLOCK_CLOSE = "<!-- /projectops:release-notes -->"
_OPEN_LINE_RE = re.compile(r"^\s*<!--\s*projectops:release-notes\b.*-->\s*$")
_CLOSE_LINE_RE = re.compile(r"^\s*<!--\s*/projectops:release-notes\s*-->\s*$")
# GitHub caps a body at 65536; notes anywhere near that are a mistake
MAXIMUM_NOTES_CHARACTERS = 30000

# ------------------------------- Other tools --------------------------------------

_RABBIT_BLOCK_RE = re.compile(
    r"<!-- This is an auto-generated comment: release notes by coderabbit\.ai -->(.*?)"
    r"<!-- end of auto-generated comment: release notes by coderabbit\.ai -->", re.DOTALL)
# Only the real bot writes this inside its block
_RABBIT_OWN_MARK = "coderabbit-ai-generated"
_RABBIT_HEADING_RE = re.compile(r"^\s*(?:#+\s*)?summary by coderabbit(?:\.ai)?\s*$", re.IGNORECASE | re.MULTILINE)
# Per-language store notes. A forgotten closing marker ends the block at </details>, else before the next
# projectops marker or at the end, so translations never turn into release notes
_STORE_NOTES_INNER = r"(?:(?!<!--\s*/?projectops:(?:store|release)-notes).)*"
STORE_NOTES_CLOSE_RE = re.compile(r"<!--\s*/projectops:store-notes\s*-->")
STORE_NOTES_RE = re.compile(
    r"<!--\s*projectops:store-notes\s*-->(?:" + _STORE_NOTES_INNER + "?" + STORE_NOTES_CLOSE_RE.pattern
    + "|" + _STORE_NOTES_INNER + "?</details>|" + _STORE_NOTES_INNER + ")", re.DOTALL)
_WHATS_CHANGED_RE = re.compile(r"^#{1,3}\s*what['’]s changed\s*$", re.IGNORECASE | re.MULTILINE)
_NOTES_TITLE_RE = re.compile("^(#{1,6})\\s*(?:release notes|\ub9b4\ub9ac\uc2a4 \ub178\ud2b8|\ub9b4\ub9ac\uc988 \ub178\ud2b8)\\s*$",
                             re.IGNORECASE | re.MULTILINE)


def _our_blocks(body: str) -> list[tuple[int, int]]:
    """(open line, close line) of every complete block. A second opening makes the earlier one a broken marker"""
    blocks, start = [], None
    for index, line in enumerate(body.split("\n")):
        if _OPEN_LINE_RE.match(line):
            start = index
        elif _CLOSE_LINE_RE.match(line) and start is not None:
            blocks.append((start, index))
            start = None
    return blocks


def _block_texts(body: str) -> list[str]:
    lines = body.split("\n")
    return ["\n".join(lines[start + 1:end]) for start, end in _our_blocks(body)]


def differing_blocks(body: str | None) -> list[str]:
    """The texts of our blocks when they do not all say the same; [] otherwise"""
    texts = _block_texts((body or "").replace("\r\n", "\n"))
    return texts if len({text.strip() for text in texts}) > 1 else []


def has_marker(body: str | None) -> bool:
    """Any of our marker lines, paired or not: the body holds notes that must not be overwritten blindly"""
    lines = (body or "").replace("\r\n", "\n").split("\n")
    return any(_OPEN_LINE_RE.match(line) or _CLOSE_LINE_RE.match(line) for line in lines)


def _from_ours(body: str) -> str | None:
    """The notes of our block; None without one, or with two that differ (which is right cannot be told)"""
    texts = _block_texts(body)
    return None if not texts or differing_blocks(body) else texts[0]


def _from_older_projectops(body: str) -> str | None:
    """CodeRabbit's markers without the bot's own mark: written by this template or typed by a person"""
    for block in _RABBIT_BLOCK_RE.findall(body):
        if _RABBIT_OWN_MARK not in block:
            return block
    heading = _RABBIT_HEADING_RE.search(body)
    if heading and not _RABBIT_BLOCK_RE.search(body):
        return body[heading.end():]
    return None


def _from_coderabbit(body: str) -> str | None:
    return next((block for block in _RABBIT_BLOCK_RE.findall(body) if _RABBIT_OWN_MARK in block), None)


def _from_release_please(body: str) -> str | None:
    if "I have created a release" not in body:
        return None
    parts = re.split(r"^---\s*$", body, flags=re.MULTILINE)
    return "\n---\n".join(parts[1:-1]) if len(parts) > 2 else None


def _from_changesets(body: str) -> str | None:
    heading = re.search(r"^# Releases\s*$", body, re.MULTILINE)
    return body[heading.end():] if heading and "Changesets release" in body else None


def _from_github(body: str) -> str | None:
    """GitHub's generated notes and Release Drafter"""
    heading = _WHATS_CHANGED_RE.search(body)
    return body[heading.end():].split("**Full Changelog**", 1)[0] if heading else None


def _from_person(body: str) -> str | None:
    """Only text a person clearly wrote as release notes: under a title that says so"""
    title = _NOTES_TITLE_RE.search(body)
    if not title:
        return None
    following = re.search(r"^#{1,%d}\s" % len(title.group(1)), body[title.end():], re.MULTILINE)
    return body[title.end():title.end() + following.start()] if following else body[title.end():]


# One row per tool, strongest first: a new tool is one row and its reader
SOURCES = (
    ("projectops", _from_ours),
    ("projectops-older", _from_older_projectops),
    ("coderabbit", _from_coderabbit),
    ("release-please", _from_release_please),
    ("changesets", _from_changesets),
    ("github", _from_github),
    ("person", _from_person),
)


def read_ours(body: str | None) -> str | None:
    return _from_ours((body or "").replace("\r\n", "\n"))


def translations(body: str | None) -> str:
    """The per-language store notes blocks of a body, "" without any"""
    return "\n".join(STORE_NOTES_RE.findall(body or ""))


def without_translations(body: str | None) -> str:
    return STORE_NOTES_RE.sub("", body or "").rstrip()


def read(body: str | None) -> tuple[str, str] | None:
    """(source, notes) of the strongest source that has notes; None when nothing is recognized"""
    text = (body or "").replace("\r\n", "\n")
    text = STORE_NOTES_RE.sub("", text)
    # Two different blocks of ours: nothing in the body is used, the ladder writes new notes and publish keeps one block
    if differing_blocks(text):
        print("::warning title=Release notes::two different release-notes blocks in the body, so none is used",
              file=sys.stderr)
        return None
    for name, reader in SOURCES:
        notes = reader(text)
        if notes is not None and public_notes(notes, should_drop_links=name in GENERATED_BY_OTHER_TOOLS):
            return name, notes
    return None


# --------------------------- What may leave the repository ------------------------

_CODE_SPAN_RE = re.compile(r"```.*?```|(?<!`)(`{1,2})(?!`)[^\n]+?(?<!`)\1(?!`)", re.DOTALL)
# <https://...> and <mailto:...> are markdown links, not tags
_HTML_TAG_RE = re.compile(r"<(?!https?://|mailto:)[^<>]+>")
# Block headings and rules that carry no note
_FRAME_LINE_RE = re.compile(
    "^\\s*(?:(?:#+\\s*)?summary by coderabbit(?:\\.ai)?\\s*$"
    "|#+\\s*(?:release notes|\ub9b4\ub9ac\uc2a4 \ub178\ud2b8|\ub9b4\ub9ac\uc988 \ub178\ud2b8)\\s*$"
    "|(?:-{3,}|\\*{3,})\\s*$)", re.IGNORECASE)
# A folded block title is markup, not a note
_SUMMARY_TAG_RE = re.compile(r"<summary>.*?</summary>", re.DOTALL | re.IGNORECASE)
# Links, authors and commit references: removed for app users and from another tool's generated notes only
_LINK_CLEANUPS = (
    (re.compile(r"<(?:https?://|mailto:)[^>\s]*>"), ""),
    (re.compile(r"\s+by @[\w\-\[\]]+ in https?://\S+"), ""),
    (re.compile(r"\s*\(\[[0-9a-f]{7,40}\]\([^)]*\)\)"), ""),
    (re.compile(r"!\[[^\]]*\]\([^)]*\)"), ""),
    (re.compile(r"\[([^\]]*)\]\([^)]*\)"), r"\1"),
    (re.compile(r"https?://[^\s)>\]]+"), ""),
    (re.compile(r"(?<![\w.`/])@[A-Za-z0-9][\w-]*(?![\w-]*/)(?:\[bot\])?"), ""),
)
_EMPTIED_LINE_RE = re.compile(r"^\s*(?:(?:[*+-]|\d+\.)\s*)?(?:[,;:()\[\]]|\*\*Full Changelog\*\*:?)*\s*$")


def _outside_code(text: str, change) -> str:
    """Apply a change to everything but code spans and fenced blocks"""
    pieces, end = [], 0
    for code in _CODE_SPAN_RE.finditer(text):
        pieces.append(change(text[end:code.start()]))
        pieces.append(code.group(0))
        end = code.end()
    pieces.append(change(text[end:]))
    return "".join(pieces)


def strip_html_tags(text: str) -> str:
    return _outside_code(text, lambda part: _HTML_TAG_RE.sub("", part))


def _remove_links(part: str) -> str:
    for pattern, replacement in _LINK_CLEANUPS:
        part = pattern.sub(replacement, part)
    return part


def remove_links(text: str) -> str:
    """Links, authors and commit references out of one piece of text (code spans stay)"""
    return _outside_code(text, _remove_links).strip()


def public_notes(text: str | None, *, should_drop_links: bool) -> str:
    """Notes without markers, comments, tags and emptied lines.

    should_drop_links also removes links, authors and commit references: True for anything app users read
    (store, TestFlight, Firebase). False keeps them for the CHANGELOG and the GitHub release
    """
    text = (text or "").replace("\r\n", "\n")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    had_content = [bool(line.strip()) for line in text.split("\n")]
    text_without_titles = _outside_code(text, lambda part: _SUMMARY_TAG_RE.sub("", part))
    if should_drop_links:
        text_without_titles = _outside_code(text_without_titles, _remove_links)
    cleaned = strip_html_tags(text_without_titles)
    lines = []
    for index, line in enumerate(cleaned.split("\n")):
        is_emptied = index < len(had_content) and had_content[index] and _EMPTIED_LINE_RE.match(line)
        if not is_emptied and not _FRAME_LINE_RE.match(line):
            lines.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


# ------------------------------- Writing ------------------------------------------

class NotesRefused(ValueError):
    """Input that would not make release notes. code and next_step tell the caller what to do"""

    def __init__(self, code: str, reason: str, next_step: str):
        super().__init__(reason)
        self.code, self.reason, self.next_step = code, reason, next_step


def clean_input(notes: str | None) -> str:
    """The notes inside whatever was handed in (bare notes or an already wrapped body)"""
    text = (notes or "").replace("\r\n", "\n")
    text = STORE_NOTES_RE.sub("", text)
    lines = text.split("\n")
    if differing_blocks(text):
        raise NotesRefused("duplicate_marker", "the notes have two different release-notes blocks",
                           "write the notes only, without any marker, and run the same command again")
    if _our_blocks(text):
        text = _from_ours(text)
    elif any(_OPEN_LINE_RE.match(line) or _CLOSE_LINE_RE.match(line) for line in lines):
        raise NotesRefused("broken_marker", "the notes have a release-notes marker without its pair",
                           "write the notes only, without any marker, and run the same command again")
    else:
        block = _RABBIT_BLOCK_RE.search(text)
        text = block.group(1) if block else text
    text = "\n".join(line for line in text.split("\n") if not _FRAME_LINE_RE.match(line)).strip()
    if not public_notes(text, should_drop_links=False):
        raise NotesRefused("empty_notes", "there is no note to publish",
                           "write at least one line such as '* what changed' and run the same command again")
    if len(text) > MAXIMUM_NOTES_CHARACTERS:
        raise NotesRefused("notes_too_long", f"the notes are longer than {MAXIMUM_NOTES_CHARACTERS} characters",
                           "shorten the notes and run the same command again")
    return text


def block(notes: str, heading: str) -> str:
    return f"{BLOCK_OPEN}\n## {heading}\n\n{clean_input(notes)}\n{BLOCK_CLOSE}"


def upsert(body: str | None, new_block: str) -> str:
    """Put our block into the body, or replace it. Nothing outside our own complete blocks is changed"""
    text = (body or "").replace("\r\n", "\n")
    blocks = _our_blocks(text)
    if not blocks:
        return (text.rstrip() + "\n\n" if text.strip() else "") + new_block + "\n"
    lines = text.split("\n")
    # later blocks first so the earlier numbers stay valid; extra copies of ours are removed
    for start, end in reversed(blocks[1:]):
        del lines[start:end + 1]
    start, end = blocks[0]
    lines[start:end + 1] = new_block.split("\n")
    return "\n".join(lines)


def _outside_ours(body: str) -> list[str]:
    lines = body.replace("\r\n", "\n").split("\n")
    for start, end in reversed(_our_blocks("\n".join(lines))):
        del lines[start:end + 1]
    return [line.strip() for line in lines if line.strip()]


def dropped_notes_comment(texts: list[str]) -> str:
    """The PR comment that keeps differing blocks before they are replaced (fenced, so no name is notified)"""
    copies = "\n\n".join(f"````markdown\n{text.strip()}\n````" for text in texts)
    return ("The body had two different release-notes blocks, so new notes were written and these two were taken out. "
            f"They are kept here:\n\n{copies}")


def write_and_verify(read_body, write_body, new_block: str, attempts: int = 3, save_dropped=None) -> bool:
    """GitHub has no conditional write: merge into the latest body, write, read back; merge again if something went

    save_dropped(comment text) keeps differing blocks elsewhere first; without it, or when it fails, the body is left alone
    """
    saved: list[str] = []
    for _ in range(attempts):
        before = read_body() or ""
        differing = differing_blocks(before)
        if differing and differing != saved:
            if save_dropped is None:
                return False
            save_dropped(dropped_notes_comment(differing))
            saved = differing
        merged = upsert(before, new_block)
        if merged != before.replace("\r\n", "\n"):
            write_body(merged)
        after = read_body() or ""
        is_block_there = _from_ours(after.replace("\r\n", "\n")) == _from_ours(new_block)
        if is_block_there and set(_outside_ours(before)) <= set(_outside_ours(after)):
            return True
    return False


# ------------------------------- Command line -------------------------------------

def _pull_request(repo: str, number: int, data: dict | None = None, *, comment: str | None = None) -> dict:
    """GET or PATCH the pull request; comment posts that text on it instead"""
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    resource, method = f"pulls/{number}", "GET" if data is None else "PATCH"
    if comment is not None:
        resource, method, data = f"issues/{number}/comments", "POST", {"body": comment}
    request = urllib.request.Request(
        f"{os.environ.get('GITHUB_API_URL', 'https://api.github.com')}/repos/{repo}/{resource}",
        data=None if data is None else json.dumps(data).encode("utf-8"), method=method,
        headers={"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}"})
    for delay in (*RETRY_DELAY_SECONDS, None):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except OSError as error:
            is_refused = isinstance(error, urllib.error.HTTPError) and error.code < 500 and error.code != 429
            if delay is None or is_refused:
                raise
            time.sleep(delay)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="release notes of a release PR body")
    commands = parser.add_subparsers(dest="command", required=True)
    detect = commands.add_parser("detect")
    detect.add_argument("--body-file", required=True)
    publish = commands.add_parser("publish")
    publish.add_argument("--repo", required=True)
    publish.add_argument("--pr", type=int, required=True)
    publish.add_argument("--notes-file", required=True)
    publish.add_argument("--heading", default="Release notes")
    args = parser.parse_args(argv)

    if args.command == "detect":
        with open(args.body_file, encoding="utf-8", errors="replace") as handle:
            found = read(handle.read())
        print(json.dumps({"source": found[0] if found else None}))
        if found and found[0] == "projectops-older":
            print("::notice title=Release notes::written by an older projectops: update the skill and templates",
                  file=sys.stderr)
        return 0

    with open(args.notes_file, encoding="utf-8", errors="replace") as handle:
        notes = handle.read()
    try:
        ours = _from_ours(notes.replace("\r\n", "\n"))
        new_block = (f"{BLOCK_OPEN}\n{ours}\n{BLOCK_CLOSE}" if ours and public_notes(ours, should_drop_links=False)
                     else block(notes, args.heading))
    except NotesRefused as refused:
        print(json.dumps({"ok": False, "code": refused.code, "reason": refused.reason, "next": refused.next_step}))
        return 1
    # The notes are still in the notes file, so the release goes on when GitHub cannot be reached
    try:
        is_kept = write_and_verify(
            lambda: _pull_request(args.repo, args.pr).get("body"),
            lambda body: _pull_request(args.repo, args.pr, {"body": body}), new_block,
            save_dropped=lambda text: _pull_request(args.repo, args.pr, comment=text))
        failure = "the PR body kept changing"
    except (OSError, ValueError) as error:
        is_kept, failure = False, f"GitHub did not answer ({error})"
    if not is_kept:
        print(f"::warning title=Release notes::{failure}; check that the notes are still in the PR body",
              file=sys.stderr)
    print(json.dumps({"ok": True, "kept": is_kept}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
