#!/usr/bin/env python3
"""Tester notes for every test build: sections build > issue > changes, one layout, stdlib only.

Option: version.yml options.test_build_notes (sections, max_changes). Limits: firebase 4000 chars, testflight 4000 bytes.
Never exits non-zero, so notes never fail a build.
  test_build_notes.py write --target firebase|testflight --output FILE --branch B --commit SHA [--build-number N]
      [--version V] [--issue-number N] [--issue-title T] [--default-branch main] [--repo-root .]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from i18n import messages  # noqa: E402
from release_notes import remove_links  # noqa: E402
from store_notes import note_groups  # noqa: E402

DEFAULT_SECTIONS = ["build", "issue", "changes"]
DEFAULT_MAX_CHANGES = 20
# One change line at most this long (paragraph-long commit subjects stay readable)
MAX_CHANGE_LINE_CHARACTERS = 120
# Usual issue-branch parents, tried besides the development and default branches
COMMON_BASE_BRANCHES = ["develop"]
# Tester notes limit per target: (maximum, unit)
TARGET_LIMITS = {"firebase": (4000, "char"), "testflight": (4000, "byte")}
GITHUB_SERVER_URL = "https://github.com"

# Commits that tell testers nothing: release bookkeeping (version commits carry [skip ci]) and merges
_SKIPPED_SUBJECT = re.compile(r"\[skip ci\]|^Merge |^Sync plugin manifest", re.I)
# Commit convention "issue title : type : content" and conventional "type(scope)!: content" > content
_PROJECTOPS_SUBJECT = re.compile(r"^.+? : [a-z]+!?(?:\([^)]*\))? : (?P<content>.+)$")
_CONVENTIONAL_SUBJECT = re.compile(r"^[a-z]+(?:\([^)]*\))?!?: (?P<content>.+)$")
# Branch convention YYYYMMDD_#number_title > issue number
_BRANCH_ISSUE = re.compile(r"#(\d+)")


def read_options(version_yml_text: str) -> dict:
    """options.test_build_notes (block or inline map) > {sections, max_changes}; defaults for missing values"""
    options = {"sections": list(DEFAULT_SECTIONS), "max_changes": DEFAULT_MAX_CHANGES}
    lines = version_yml_text.splitlines()
    for index, line in enumerate(lines):
        match = re.match(r"^(\s*)test_build_notes:(.*)$", line)
        if not match:
            continue
        # Inline map on the key line, else the more-indented lines under it
        body = [match.group(2)]
        indent = len(match.group(1))
        for child in lines[index + 1:]:
            if not child.strip() or child.lstrip().startswith("#"):
                continue
            if len(child) - len(child.lstrip()) <= indent:
                break
            body.append(child)
        text = "\n".join(body)
        sections = re.search(r"sections:\s*\[([^\]]*)\]", text)
        if sections:
            names = [name.strip().strip("\"'") for name in sections.group(1).split(",")]
            options["sections"] = [name for name in names if name in SECTION_BUILDERS] or list(DEFAULT_SECTIONS)
        limit = re.search(r"max_changes:\s*(\d+)", text)
        if limit:
            options["max_changes"] = int(limit.group(1))
        break
    return options


def read_development_branch(version_yml_text: str) -> str:
    """development_branch > deploy_branch (old name) > develop"""
    for key in ("development_branch", "deploy_branch"):
        match = re.search(rf"^\s+{key}:\s*[\"']?([^\"'\s#]+)", version_yml_text, re.M)
        if match:
            return match.group(1)
    return "develop"


def _git(repo_root: str, *arguments: str) -> str:
    """git output, empty string on any failure (shallow clone, missing ref)"""
    completed = subprocess.run(["git", *arguments], cwd=repo_root, capture_output=True,
                               encoding="utf-8", errors="replace")
    return completed.stdout.strip() if completed.returncode == 0 else ""


def to_change_line(subject: str) -> str:
    """Commit subject > tester line (convention prefix and links removed)"""
    text = remove_links(subject)
    for pattern in (_PROJECTOPS_SUBJECT, _CONVENTIONAL_SUBJECT):
        match = pattern.match(text)
        if match:
            text = match.group("content").strip()
            break
    if len(text) > MAX_CHANGE_LINE_CHARACTERS:
        text = text[:MAX_CHANGE_LINE_CHARACTERS - 1].rstrip() + "…"
    return text


def collect_branch_changes(repo_root: str, commit: str, base_ref: str) -> list[str]:
    """Commits in base_ref..commit > de-duplicated tester lines, newest first"""
    log = _git(repo_root, "log", "--no-merges", "--format=%s", f"{base_ref}..{commit}")
    seen: list[str] = []
    for subject in log.splitlines():
        if not subject.strip() or _SKIPPED_SUBJECT.search(subject):
            continue
        line = to_change_line(subject)
        if line and line not in seen:
            seen.append(line)
    return seen


def collect_release_changes(repo_root: str, version: str) -> list[str]:
    """CHANGELOG.json entry of version > item lines (empty when missing)"""
    try:
        changelog = json.loads((Path(repo_root) / "CHANGELOG.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    release = next((item for item in changelog.get("releases") or [] if str(item.get("version")) == version), None)
    if not release:
        return []
    items = [entry for _, entries in note_groups(release.get("parsed_changes")) for entry in entries]
    return [line for line in map(to_change_line, items) if line]


def read_release_branch(version_yml_text: str) -> str:
    """metadata.release_branch (old name deploy_trigger_branch), the branch that deploys; "" when unset"""
    for key in ("release_branch", "deploy_trigger_branch"):
        match = re.search(rf"^\s+{key}:\s*[\"']?([A-Za-z0-9._/-]+)", version_yml_text, re.MULTILINE)
        if match:
            return match.group(1)
    return ""


def pick_base_ref(repo_root: str, commit: str, branch: str, default_branch: str, development_branch: str,
                  release_branch: str = "") -> str:
    """Nearest parent branch: of develop, the development branch and the default branch on origin, the one fewest
    commits behind the build commit (version.yml can name a branch the issue branch was not cut from).
    Building the default branch itself > the release branch when it is a separate one (what is not released yet),
    else "" (the CHANGELOG entry is used)"""
    if branch == default_branch:
        is_separate = release_branch and release_branch != default_branch
        if is_separate and _git(repo_root, "rev-parse", "--verify", "--quiet", f"origin/{release_branch}"):
            return f"origin/{release_branch}"
        return ""
    candidates = []
    for name in [*COMMON_BASE_BRANCHES, development_branch, default_branch]:
        if name == branch or name in candidates:
            continue
        if _git(repo_root, "rev-parse", "--verify", "--quiet", f"origin/{name}"):
            candidates.append(name)
    counts = {}
    for name in candidates:
        count = _git(repo_root, "rev-list", "--count", f"origin/{name}..{commit}")
        if count.isdigit():
            counts[name] = int(count)
    return f"origin/{min(counts, key=counts.get)}" if counts else ""


def build_section(context: dict) -> list[str]:
    title_key = "test_build_notes.title_number" if context["build_number"] else "test_build_notes.title"
    title = messages.t(title_key, context["lang"], build_number=context["build_number"])
    if context["version"]:
        title += f" · v{context['version']}"
    commit = context["commit_short"]
    if context["commit_date"]:
        commit += f" · {context['commit_date']}"
    return [title, messages.t("test_build_notes.branch", context["lang"], branch=context["branch"]),
            messages.t("test_build_notes.commit", context["lang"], commit=commit)]


def issue_section(context: dict) -> list[str]:
    if not context["issue_number"]:
        return []
    lines = [messages.t("test_build_notes.issue", context["lang"], issue_number=context["issue_number"],
                        issue_title=context["issue_title"]).rstrip()]
    if context["repo"]:
        lines.append(f"{context['server_url']}/{context['repo']}/issues/{context['issue_number']}")
    return lines


def changes_section(context: dict) -> list[str]:
    changes, heading = context["changes"], context["changes_heading"]
    if not changes:
        return []
    shown = changes[:context["max_changes"]]
    lines = [heading, *[f"- {line}" for line in shown]] if shown else [heading]
    if len(changes) > len(shown):
        lines.append(messages.t("test_build_notes.more", context["lang"], count=len(changes) - len(shown)))
    return lines


# Section name > builder (a new section is one function here plus its name in the option docs)
SECTION_BUILDERS = {"build": build_section, "issue": issue_section, "changes": changes_section}


def render_notes(context: dict, sections: list[str]) -> str:
    """Sections > text; build and issue lines read as one header block"""
    blocks = [SECTION_BUILDERS[name](context) for name in sections]
    if sections[:2] == ["build", "issue"]:
        blocks = [blocks[0] + blocks[1], *blocks[2:]]
    return "\n\n".join("\n".join(block) for block in blocks if block)


def fit_to_limit(context: dict, sections: list[str], target: str) -> tuple[str, bool]:
    """Over the target limit > fewer change lines (rest become 'and N more'); hard cut only as a last resort"""
    maximum, unit = TARGET_LIMITS[target]
    measure = (lambda text: len(text.encode("utf-8"))) if unit == "byte" else len
    text = render_notes(context, sections)
    if measure(text) <= maximum:
        return text, False
    for shown in range(min(context["max_changes"], len(context["changes"])) - 1, -1, -1):
        text = render_notes({**context, "max_changes": shown}, sections)
        if measure(text) <= maximum:
            return text, True
    while measure(text) > maximum:
        text = text[:-1]
    return text, True


def command_write(args: argparse.Namespace) -> dict:
    repo_root = args.repo_root
    try:
        version_yml_text = (Path(repo_root) / "version.yml").read_text(encoding="utf-8")
    except OSError:
        version_yml_text = ""
    options = read_options(version_yml_text)
    lang = messages.resolve_language(str(Path(repo_root) / "version.yml"))
    issue_number = args.issue_number or (_BRANCH_ISSUE.search(args.branch or "") or [None, ""])[1]

    # Change list (branch commits, else the release entry on the default branch)
    changes, heading = [], ""
    if "changes" in options["sections"]:
        base_ref = pick_base_ref(repo_root, args.commit, args.branch, args.default_branch, read_development_branch(version_yml_text),
                                 read_release_branch(version_yml_text))
        if base_ref:
            changes = collect_branch_changes(repo_root, args.commit, base_ref)
            heading = messages.t("test_build_notes.changes", lang, count=len(changes))
        if not changes and args.version:
            changes = collect_release_changes(repo_root, args.version)
            heading = messages.t("test_build_notes.release_changes", lang, version=args.version)

    context = {
        "lang": lang, "build_number": args.build_number, "version": args.version, "branch": args.branch,
        "commit_short": _git(repo_root, "rev-parse", "--short=7", args.commit) or args.commit[:7], "commit_date": _git(repo_root, "log", "-1", "--format=%cd", "--date=format:%Y-%m-%d %H:%M", args.commit),
        "issue_number": issue_number, "issue_title": args.issue_title, "repo": args.repo, "server_url": args.server_url,
        "changes": changes, "changes_heading": heading, "max_changes": options["max_changes"],
    }
    text, is_truncated = fit_to_limit(context, options["sections"], args.target)
    Path(args.output).write_text(text + "\n", encoding="utf-8")
    return {"ok": True, "output": args.output, "sections": options["sections"], "changes": len(changes),
            "is_truncated": is_truncated, "language": lang}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Tester notes for test builds")
    sub = parser.add_subparsers(dest="command", required=True)
    write = sub.add_parser("write")
    write.add_argument("--target", choices=sorted(TARGET_LIMITS), required=True)
    write.add_argument("--output", required=True)
    write.add_argument("--branch", default="")
    write.add_argument("--commit", default="HEAD")
    write.add_argument("--build-number", default="")
    write.add_argument("--version", default="")
    write.add_argument("--issue-number", default="")
    write.add_argument("--issue-title", default="")
    write.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    write.add_argument("--server-url", default=os.environ.get("GITHUB_SERVER_URL", GITHUB_SERVER_URL))
    write.add_argument("--default-branch", default="main")
    write.add_argument("--repo-root", default=".")
    args = parser.parse_args(argv)
    try:
        result = command_write(args)
    except Exception as error:  # notes must never fail the build
        result = {"ok": False, "code": "notes_failed", "summary": f"[test build notes] failed : {error}"}
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
