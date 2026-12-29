import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]


def _skill_doc_paths():
    return [
        *sorted((ROOT / "skills").glob("*/SKILL.md")),
        *sorted((ROOT / "skills" / "references").glob("*.md")),
    ]


def test_skill_doc_reference_paths_exist():
    """Check that every reference path the docs point to actually exists.

    #543: in SKILL.md, `references/x.md` means the skill's own folder, so shared docs
    must be `../references/x.md`. Getting this prefix wrong left 50 places in 16 skills
    pointing at missing paths; the issue-creation procedure doc could not be found and
    the duplicate check and approval gate were skipped.

    common-rules.md had this check as a heredoc snippet, but it had to be run by hand,
    so nobody ran it. Moved here so CI runs it every time (#612).

    Only paths with a directory prefix are checked — bare file names (`impl.md`) cannot be
    told apart from temp file names or table entries and cause false positives.
    """
    # Also check cross-skill references like `../<other skill>/references/x.md`. Matching only the tail
    # drops the leading path, resolves it to the own folder, and misses broken references.
    pattern = re.compile(r"`((?:\.\./)*(?:[a-z0-9_.-]+/)*references/[a-z0-9_-]+\.md)`")
    broken, checked = [], 0
    for path in _skill_doc_paths():
        for m in pattern.finditer(path.read_text(encoding="utf-8")):
            checked += 1
            target = (path.parent / m.group(1)).resolve()
            if not target.exists():
                broken.append(f"{path.relative_to(ROOT).as_posix()}: {m.group(1)}")

    assert checked > 0, "found no references at all — the check is running empty"
    assert broken == [], "points to docs that do not exist:\n" + "\n".join(broken)


@pytest.mark.parametrize("cli_path", [
    "skills/pro-commit/scripts/commit_cli.py",
    "skills/pro-report/scripts/report_cli.py",
    "skills/pro-review/scripts/review_cli.py",
    "skills/pro-github/scripts/github_cli.py",
    "skills/pro-changelog-deploy/scripts/changelog_cli.py",
])
def test_cli_bad_args_emits_json(cli_path):
    """A skill CLI answers JSON on stdout even for an unknown subcommand"""
    proc = subprocess.run([sys.executable, str(ROOT / cli_path), "nonexistent-sub"], capture_output=True,
                          encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert proc.stdout.strip(), f"stdout empty, stderr={proc.stderr}"
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["ok"] is False and out["code"] == "bad_args"


# Calls that handle no non-ASCII and need no PYTHONIOENCODING (file path, reason).
# Adding one here requires evidence that input and output are digits and English only.
_ASCII_ONLY_PYTHON_CALLS = {
    # Prints only the PR number (integer)
    ("skills/pro-changelog-deploy/SKILL.md", "get('number','')"),
    # Only checks package presence via exit code (no output)
    ("skills/pro-ssh/SKILL.md", 'import paramiko'),
}


def _bash_logical_lines(text):
    """Return ```bash blocks as logical commands, joining backslash continuations."""
    for block in re.findall(r"```(?:bash|sh)\n(.*?)```", text, re.S):
        block = re.sub(r"\\\n\s*", " ", block)
        yield from block.splitlines()


def test_python_calls_in_skill_docs_force_utf8_stdio():
    """#653: `$PYTHON` calls that carry Korean text must set PYTHONIOENCODING=utf-8.

    On Windows, where the default encoding is not UTF-8, python writes stdout as cp949 etc.,
    so Korean captured by command substitution got committed garbled. In practice only the
    second call (`-c`) in pro-commit step 6 was missing it.

    Kept narrow: variable assignment (`PYTHON=`), `-z` checks and `-m pip` are out of scope,
    and digit-only calls go in the allow list above with a reason.
    """
    call = re.compile(r'"?\$PYTHON"?\s+(?:-c\b|"?[\w$/{}.~-]+\.py\b|"\$\w+(?:_PATH|_SCRIPT)")')
    failures = []
    for path in _skill_doc_paths():
        rel = path.relative_to(ROOT).as_posix()
        for line in _bash_logical_lines(path.read_text(encoding="utf-8")):
            stripped = line.strip()
            if stripped.startswith(("PYTHON=", "[ -z", "if ", "#")):
                continue
            if not call.search(line) or "PYTHONIOENCODING=utf-8" in line:
                continue
            if any(rel == f and key in line for f, key in _ASCII_ONLY_PYTHON_CALLS):
                continue
            failures.append(f"{rel}: {stripped[:100]}")
    assert failures == []


def _frontmatter_description(path):
    """frontmatter description value. Strips double and single quotes; block scalars fail instead of passing silently."""
    m = re.search(r"^description:[ \t]*(.*)$", path.read_text(encoding="utf-8"), re.MULTILINE)
    if not m:
        return ""
    value = m.group(1).strip()
    assert not re.match(r"^[|>][+-]?\d*$", value), f"{path}: block scalar description is not supported"
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value


def test_descriptions_short_and_english():
    """description is loaded into every session context. Short, and in English for users worldwide (#864)."""
    paths = [*sorted((ROOT / "skills").glob("pro-*/SKILL.md")),
             *sorted((ROOT / "plugins").glob("*/skills/pro-*/SKILL.md"))]
    bad = []
    for p in paths:
        d = _frontmatter_description(p)
        if not d or len(d) > 300 or re.search(r"[가-힣]", d):
            bad.append(f"{p.parent.name}: {len(d)}")
    assert bad == []


# Account plugin rules from https://claude.com/docs/plugins/platform-support: the Claude app and Cowork
# refuse a plugin with a top-level bin/ directory, and cap a plugin at 5,000 files and 200 MB.
_ACCOUNT_PLUGIN_ROOTS = ("", "plugins/projectops-extras")
_ACCOUNT_PLUGIN_MAX_FILES = 5000
_ACCOUNT_PLUGIN_MAX_BYTES = 200 * 1024 * 1024
_SKILL_NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def _tracked_files(prefix):
    out = subprocess.run(["git", "ls-files", "-z", "--", prefix or "."], cwd=ROOT, capture_output=True,
                         encoding="utf-8", errors="replace", check=True).stdout
    return [p for p in out.split("\0") if p]


def test_plugins_install_on_claude_app_and_cowork():
    """Both plugins stay installable from Customize > Plugins: no top-level bin/, within the file and size caps."""
    problems = []
    for prefix in _ACCOUNT_PLUGIN_ROOTS:
        files = _tracked_files(prefix)
        rel = [p[len(prefix) + 1:] if prefix else p for p in files]
        label = prefix or "projectops"
        if any(p.startswith("bin/") for p in rel):
            problems.append(f"{label}: top-level bin/ makes the Claude app and Cowork refuse the plugin")
        if len(files) > _ACCOUNT_PLUGIN_MAX_FILES:
            problems.append(f"{label}: {len(files)} files > {_ACCOUNT_PLUGIN_MAX_FILES}")
        size = sum((ROOT / p).stat().st_size for p in files if (ROOT / p).is_file())
        if size > _ACCOUNT_PLUGIN_MAX_BYTES:
            problems.append(f"{label}: {size} bytes > {_ACCOUNT_PLUGIN_MAX_BYTES}")
    assert problems == []


def test_skill_frontmatter_meets_account_skill_rules():
    """Folder name equals `name` (lowercase, digits, hyphens, up to 64) and the description is at most 1,024 characters."""
    bad = []
    for p in [*sorted((ROOT / "skills").glob("*/SKILL.md")),
              *sorted((ROOT / "plugins").glob("*/skills/*/SKILL.md"))]:
        m = re.search(r"^name:[ \t]*(.*)$", p.read_text(encoding="utf-8"), re.MULTILINE)
        name = m.group(1).strip().strip("\"'") if m else ""
        if name != p.parent.name or len(name) > 64 or not _SKILL_NAME.match(name):
            bad.append(f"{p.parent.name}: name {name!r}")
        if not _frontmatter_description(p) or len(_frontmatter_description(p)) > 1024:
            bad.append(f"{p.parent.name}: description")
    assert bad == []




def test_generated_copies_match_their_originals():
    # the local run before a release catches a stale copy
    checked = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "sync_extras.py"), "--check"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr


def test_python_minimum_has_one_value():
    # The number lives in src/core/python-minimum.txt; documents that must spell it out have to agree
    minimum = (ROOT / "src" / "core" / "python-minimum.txt").read_text(encoding="utf-8").strip()
    probe = "sys.version_info < (%s)" % ", ".join(minimum.split("."))
    for relative in ("skills/references/script-invocation.md", "skills/references/preferences.md"):
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert probe in text and f"Python {minimum} or newer" in text, relative
    assert f"Python {minimum} or newer" in (ROOT / "README.md").read_text(encoding="utf-8")
