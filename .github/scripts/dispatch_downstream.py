#!/usr/bin/env python3
"""
dispatch_downstream.py

When a release PR is merged with the default token (GITHUB_TOKEN), explicitly wake the follow-up workflows
that should have run on the base branch push (issue #551).

Why: GitHub does not re-trigger workflows from pushes made by GITHUB_TOKEN
(prevents infinite loops). Merging with a PAT has no such limit, so this script is not needed then.
workflow_dispatch events, however, can be triggered with GITHUB_TOKEN — this uses that.

Targets are found among workflows actually installed in the repo, not a fixed list, because
deploy workflows differ per project type. All conditions must hold to wake one:
  1) triggered by a push to the base branch  — should it have run?
  2) its push paths / paths-ignore filter matches a file of the release
  3) supports workflow_dispatch              — is there a way to wake it?

The files of the release are what the released commits changed: --changed-base...--changed-head, without
--release-commit (the version bump the release itself made: it writes every project's version file, so it would
match every folder filter). Of that commit only version.yml and the CHANGELOG files count. When the files
cannot be determined, 2) is not applied and everything is woken.

Without 3) there is no way to wake it. Instead of skipping silently, print the name so the user decides.

  - Commands: scan | dispatch
  - Output: always JSON (ok / data / next)

Usage:
  python3 dispatch_downstream.py scan --branch main
  GITHUB_TOKEN=... python3 dispatch_downstream.py dispatch --repo owner/name --branch main
  GITHUB_TOKEN=... python3 dispatch_downstream.py dispatch --repo owner/name --branch deploy \
      --skip-woken-by PROJECT-VERSION-CONTROL   (after a safety-net bump)
  ... --changed-base <base before the release> --changed-head <released head> [--release-commit <bump commit>]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
from pathlib import Path

import github_api
from i18n.messages import t as message

WORKFLOWS_DIR = Path(".github/workflows")

# This workflow itself runs on the release PR event, so it is not a push target. Even if renamed it is
# filtered by the trigger check below (push+branch), but the intent is recorded.
SELF = "PROJECT-COMMON-RELEASE-CHANGELOG"

# Workflows that must not be woken — they rightly run on push but are harmful "right after a release merge".
#
# VERSION-CONTROL: a safety net that must fire only on "a direct main push that skipped the release PR".
#   Waking it after a release merge directly contradicts its design. Its guard checks only
#   HEAD^..HEAD when github.event.before is missing, and dispatch has no before.
#   If a follow-up commit such as the README update lands first, that range has no version.yml, the guard leaks
#   and the version goes up once more. Exclude it outright instead of relying on order.
EXCLUDE = {"PROJECT-COMMON-VERSION-CONTROL"}
USER_AGENT = "projectops-dispatch-downstream"
# Files of the release's own bump commit that still count: written on every release, never inside a project folder
RELEASE_RECORD_FILES = {"version.yml", "CHANGELOG.json", "CHANGELOG.md"}


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, encoding="utf-8", errors="replace").stdout


def _diff_names(spec: str) -> list[str]:
    # --no-renames lists the old path of a moved file too
    return [name for name in _git("diff", "--name-only", "--no-renames", "-z", spec).split("\0") if name]


def _is_ancestor(commit: str, head: str) -> bool:
    result = subprocess.run(["git", "merge-base", "--is-ancestor", commit, head], capture_output=True)
    if result.returncode > 1:
        raise subprocess.CalledProcessError(result.returncode, result.args, stderr=result.stderr.decode("utf-8", "replace"))
    return result.returncode == 0


def changed_files(base: str, head: str, release_commit: str = "") -> tuple[list[str] | None, str]:
    """(files the release changed, "") or (None, why they cannot be determined)"""
    if not (base and head):
        return None, "no release range was given"
    try:
        if _git("rev-parse", "--is-shallow-repository").strip() == "true":
            return None, "the checkout is shallow"
        if release_commit and _is_ancestor(release_commit, head):
            # The bump sits inside the range (release PR): compare around it
            files = set(_diff_names(f"{base}...{release_commit}^")) | set(_diff_names(f"{release_commit}..{head}"))
        else:
            files = set(_diff_names(f"{base}...{head}"))
        # Only the release's own records: the released code was merged earlier (a repeated release), or there is none
        if files and not files - RELEASE_RECORD_FILES:
            return None, "the range holds only version and changelog files"
        if not files and release_commit:
            return None, "the range holds only the version bump"
        if release_commit:
            files |= RELEASE_RECORD_FILES & set(_diff_names(f"{release_commit}^..{release_commit}"))
    except (OSError, subprocess.CalledProcessError) as e:
        detail = (getattr(e, "stderr", "") or str(e)).strip().split("\n")[0]
        return None, f"git could not compare {base} with {head}: {detail}"
    if not files:
        return None, "the range has no changed files"
    return sorted(files), ""


def _pattern_regex(pattern: str) -> re.Pattern:
    """GitHub filter pattern > regex over the whole path: * stops at /, ** does not, ? + [] act on what precedes"""
    out, i = [], 0
    while i < len(pattern):
        ch = pattern[i]
        if pattern.startswith("**", i):
            at_segment_start = i == 0 or pattern[i - 1] == "/"
            if at_segment_start and pattern.startswith("**/", i):
                out.append("(?:.*/)?")
                i += 3
            else:
                out.append(".*")
                i += 2
            continue
        if ch == "*":
            out.append("[^/]*")
        elif ch in "?+" and out:
            if pattern[i - 1] in "*?+":
                raise re.error(f"{ch} after {pattern[i - 1]} in {pattern!r}")
            out.append(ch)
        elif ch == "[":
            if "]" not in pattern[i + 1:]:
                raise re.error(f"unclosed [ in {pattern!r}")
            end = pattern.index("]", i + 1)
            out.append(pattern[i:end + 1])
            i = end
        elif ch == "\\" and i + 1 < len(pattern):
            i += 1
            out.append(re.escape(pattern[i]))
        else:
            out.append(re.escape(ch))
        i += 1
    return re.compile("".join(out) + r"\Z")


def is_path_filter_matched(paths: list[str], paths_ignore: list[str], files: list[str]) -> bool:
    """Would GitHub start a push workflow for these files? Later patterns win; ! takes a match back"""
    def is_listed(patterns: list[str], name: str) -> bool:
        listed = False
        for pattern in patterns:
            is_negated = pattern.startswith("!")
            if _pattern_regex(pattern[1:] if is_negated else pattern).match(name):
                listed = not is_negated
        return listed

    if paths:
        return any(is_listed(paths, name) for name in files)
    if paths_ignore:
        return any(not is_listed(paths_ignore, name) for name in files)
    return True


# One YAML list item. Anything else (anchor, alias, tag, mapping, multi-line value, escapes) is not read
_QUOTED_ITEM = "'(?:[^']|'')*'|\"[^\"\\\\]*\""
_PLAIN_ITEM_RE = re.compile(r"""[^-?:,\[\]{}#&*!|>'"%@`\s]|[-?:](?=\S)""")
_FLOW_ITEM_RE = re.compile(rf"""\s*({_QUOTED_ITEM}|[^,\[\]{{}}#'"]+)\s*(,|(?=\]))""")
_COMMENT_RE = re.compile(r"(?:^|\s+)#.*$")


def _scalar(text: str) -> str | None:
    """The pattern a plain or quoted scalar stands for; None when it cannot be read for certain"""
    text = text.strip()
    if text[:1] in ("'", '"'):
        quoted = re.match(rf"({_QUOTED_ITEM})(?:\s+#.*)?$", text)
        if not quoted:
            return None
        inner = quoted.group(1)[1:-1]
        return (inner.replace("''", "'") if text[0] == "'" else inner) or None
    value = re.split(r"\s+#", text, maxsplit=1)[0].rstrip()
    if not _PLAIN_ITEM_RE.match(value) or ": " in value or value.endswith(":"):
        return None
    return value


def _flow_values(value: str) -> list[str] | None:
    """Items of a one-line [a, 'b'] list, a comment may follow; None when it cannot be read"""
    values, at = [], 1
    while not value[at:].lstrip().startswith("]"):
        item = _FLOW_ITEM_RE.match(value, at)
        if not item:
            return None
        values.append(_scalar(item.group(1)))
        at = item.end()
    rest = value[at:].lstrip()[1:]
    if not values or None in values or (rest and not re.match(r"\s+#", rest)):
        return None
    return values


def _push_path_filters(lines: list[str]) -> dict:
    """on.push paths and paths-ignore. filter_problem names what could not be read; the lists are then empty"""
    filters: dict[str, list[str]] = {"paths": [], "paths-ignore": []}
    problems: list[str] = []
    in_on = in_push = False
    key_name, key_indent, item_indent = "", 0, None

    def close_block() -> None:
        nonlocal key_name
        if key_name and not filters[key_name]:
            problems.append(f"{key_name}: has no readable item")
        key_name = ""

    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if key_name:
            item = re.match(r"^\s*-(?:\s+(.*))?$", line)
            if item and indent >= key_indent and item_indent in (None, indent):
                item_indent = indent
                value = _scalar(item.group(1) or "")
                if value is None:
                    problems.append(f"{key_name} item {line.strip()!r}")
                else:
                    filters[key_name].append(value)
                continue
            if indent > key_indent:
                problems.append(f"{key_name} line {line.strip()!r}")
                continue
            close_block()
        if re.match(r"^on:", line):
            in_on = True
            continue
        if in_on and re.match(r"^[a-zA-Z_\"']", line):
            in_on = in_push = False
        if not in_on:
            continue
        push = re.match(r"^\s{2}push:(.*)$", line)
        if push:
            in_push = True
            if _COMMENT_RE.sub("", push.group(1)).strip():
                problems.append(f"push: {push.group(1).strip()!r}")
            continue
        if indent <= 2:
            in_push = False
        if not in_push:
            continue
        if line.lstrip().startswith("<<"):
            problems.append(f"merge key {line.strip()!r}")
            continue
        key = re.match(r"""^\s+(["']?)(paths|paths-ignore)\1\s*:(.*)$""", line)
        if not key:
            continue
        name, value = key.group(2), key.group(3).strip()
        if not value or value.startswith("#"):
            key_name, key_indent, item_indent = name, indent, None
            continue
        values = _flow_values(value) if value.startswith("[") else None
        if values is None:
            problems.append(f"{name}: {value!r}")
        else:
            filters[name] += values
    close_block()
    if filters["paths"] and filters["paths-ignore"]:
        problems.append("both paths and paths-ignore")
    if filters["paths"] and all(pattern.startswith("!") for pattern in filters["paths"]):
        problems.append("paths holds only ! patterns")
    if problems:
        filters = {"paths": [], "paths-ignore": []}
    return {**filters, "filter_problem": "; ".join(problems)}


def _strip_comments(text: str) -> str:
    """Remove comment lines — so example triggers in comments are not mistaken for real ones."""
    return "\n".join(l for l in text.split("\n") if not re.match(r"^\s*#", l))


def parse_triggers(text: str, branch: str) -> dict:
    """Extract only the needed trigger info from workflow YAML.

    Why no real YAML parser: workflows in this repo contain 0-indent heredocs that make
    strict parsers fail (GitHub itself handles them). Only the trigger block matters here, so
    a line-by-line scan is safer.
    """
    body = _strip_comments(text)
    lines = body.split("\n")

    has_dispatch = any(re.match(r"^\s*workflow_dispatch:", l) for l in lines)

    # Find the branches list under push: inside the on: block (3 forms: ["x"] / newline "- x" / single value x)
    in_on = False
    in_push = False
    in_branch_list = False
    has_branches_key = False
    push_branches: list[str] = []
    for line in lines:
        if re.match(r"^on:", line):
            in_on = True
            continue
        if in_on and re.match(r"^[a-zA-Z_]", line):  # another top-level key -> end of on block
            in_on = False
            in_push = False
        if not in_on:
            continue
        if re.match(r"^\s{2}push:", line):
            in_push = True
            continue
        if in_push and re.match(r"^\s{2}[a-zA-Z_]+:", line):  # another event at the same depth as push
            in_push = False
        if not in_push:
            in_branch_list = False
            continue
        # Newline list: "- x" on the lines after branches:
        if in_branch_list:
            item = re.match(r"^\s+-\s*[\"']?([^\"'\s#]+)", line)
            if item:
                push_branches.append(item.group(1))
                continue
            if line.strip():
                in_branch_list = False
        key = re.match(r"^\s+branches:\s*(.*?)\s*$", line)
        if not key:
            continue
        has_branches_key = True
        value = key.group(1)
        inline = re.match(r"^\[(.*?)\]", value)
        if inline:
            push_branches += [b.strip().strip("\"'") for b in inline.group(1).split(",") if b.strip()]
        elif value == "":
            in_branch_list = True
        else:
            push_branches.append(value.strip("\"'"))

    return {
        "workflow_dispatch": has_dispatch,
        "workflow_run_of": _workflow_run_sources(lines),
        "push_branches": push_branches,
        "on_push_branch": branch in push_branches,
        # branches: present but value unreadable — report as unreachable so it does not drop silently
        "branches_unreadable": has_branches_key and not push_branches,
        **_push_path_filters(lines),
    }


def _workflow_run_sources(lines: list[str]) -> list[str]:
    """Workflow names listed under on.workflow_run.workflows (inline ["A"] or "- A" lines)."""
    names: list[str] = []
    in_run = False
    in_list = False
    for line in lines:
        if re.match(r"^\s{2}workflow_run:", line):
            in_run = True
            continue
        if in_run and (re.match(r"^\s{0,2}[a-zA-Z_]+:", line) or re.match(r"^[a-zA-Z_]", line)):
            in_run = False
        if not in_run:
            continue
        if in_list:
            item = re.match(r"^\s+-\s*[\"']?([^\"'#]+?)[\"']?\s*(#.*)?$", line)
            if item:
                names.append(item.group(1).strip())
                continue
            if line.strip():
                in_list = False
        key = re.match(r"^\s+workflows:\s*(.*?)\s*$", line)
        if not key:
            continue
        inline = re.match(r"^\[(.*?)\]", key.group(1))
        if inline:
            names += [n.strip().strip("\"'") for n in inline.group(1).split(",") if n.strip()]
        elif key.group(1) == "":
            in_list = True
    return names


def scan(branch: str, workflows_dir: Path = WORKFLOWS_DIR, skip_woken_by: str = "",
         files: list[str] | None = None) -> dict:
    """Scan installed workflows and split them into wake targets and unwakeable ones.

    skip_woken_by: a workflow name; workflows that already follow it through workflow_run wake themselves
    when it finishes, so dispatching them as well would run them twice.
    files: what the release changed; None when unknown, then path filters are not applied.
    """
    targets, unreachable, unmatched = [], [], []
    if workflows_dir.is_dir():
        for path in sorted(workflows_dir.iterdir()):
            if not path.is_file() or path.suffix not in (".yaml", ".yml"):
                continue
            if path.stem == SELF or path.stem in EXCLUDE:
                continue
            try:
                info = parse_triggers(path.read_text(encoding="utf-8"), branch)
            except Exception as e:
                # Undecidable — do not wake, but keep it in the result to surface for manual checking
                sys.stderr.write(f"  ⚠️ Could not read triggers: {path.name} ({type(e).__name__}: {e})\n")
                unreachable.append(path.name)
                continue
            if info["branches_unreadable"]:
                sys.stderr.write(f"  ⚠️ Could not read push.branches: {path.name}\n")
                unreachable.append(path.name)
                continue
            if not info["on_push_branch"]:
                continue
            if skip_woken_by and skip_woken_by in info["workflow_run_of"]:
                continue
            if files is not None and info["filter_problem"]:
                sys.stderr.write(f"  ⚠️ Could not read the path filter of {path.name}, triggering it: "
                                 f"{info['filter_problem']}\n")
            elif files is not None:
                try:
                    is_matched = is_path_filter_matched(info["paths"], info["paths-ignore"], files)
                except re.error as e:
                    sys.stderr.write(f"  ⚠️ Could not read the path filter of {path.name}, triggering it: {e}\n")
                    is_matched = True
                if not is_matched:
                    unmatched.append(path.name)
                    continue
            (targets if info["workflow_dispatch"] else unreachable).append(path.name)
    return {"targets": targets, "unreachable": unreachable, "unmatched": unmatched}


def _scan_release(args) -> dict:
    # A repeated job no longer knows what the earlier attempt deployed: its range can miss the released changes
    if os.environ.get("GITHUB_RUN_ATTEMPT", "1") != "1":
        files, why_unknown = None, "this is a re-run of the job"
    else:
        files, why_unknown = changed_files(args.changed_base, args.changed_head, args.release_commit)
    if files is None:
        sys.stderr.write(f"  ℹ️ Path filters not applied, every workflow is triggered: {why_unknown}\n")
    else:
        sys.stderr.write(f"  ℹ️ Path filters checked against {len(files)} files of this release\n")
    return scan(args.branch, skip_woken_by=args.skip_woken_by, files=files)


def _dispatch_one(repo: str, token: str, filename: str, ref: str) -> tuple[bool, str]:
    url = f"{github_api.API_ROOT}/repos/{repo}/actions/workflows/{filename}/dispatches"
    try:
        status, _ = github_api.send("POST", url, token, {"ref": ref}, user_agent=USER_AGENT)
        return (200 <= status < 300), f"HTTP {status}"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code} {e.reason}"
    except Exception as e:  # network errors etc. — never fail the release itself
        return False, f"{type(e).__name__}: {e}"


# workflow states from the API: a person turned it off (skip) / GitHub turned it off after no activity (failure)
STATE_TURNED_OFF_BY_PERSON = "disabled_manually"
STATE_TURNED_OFF_BY_INACTIVITY = "disabled_inactivity"
INACTIVITY_DETAIL = "turned off by GitHub after inactivity: enable it again in the Actions tab"


def _workflow_states(repo: str, token: str) -> dict[str, str]:
    """File name -> state of the repository workflows; empty when the list cannot be read (then all are tried)"""
    try:
        listed = github_api.request("GET", f"{github_api.API_ROOT}/repos/{repo}/actions/workflows?per_page=100",
                                    token, None, user_agent=USER_AGENT)
        return {Path(item["path"]).name: str(item.get("state", "")) for item in listed.get("workflows", [])}
    except Exception as e:
        sys.stderr.write(f"  ⚠️ Could not read which workflows are turned off: {type(e).__name__}\n")
        return {}


def _is_held_play_workflow(filename: str, version_file: Path = Path("version.yml")) -> bool:
    """A Play workflow while the Android store review policy is hold: being off is what the owner asked for"""
    if "PLAYSTORE" not in filename or not version_file.is_file():
        return False
    try:
        import store_review
        return store_review.read_review_policy(version_file.read_text(encoding="utf-8"), "android") == "hold"
    except Exception:
        return False


def _skipped_entry(filename: str) -> dict:
    is_held = _is_held_play_workflow(filename)
    reason = "turned off in this repository" + ("; the Android store review policy is hold" if is_held else "")
    return {"workflow": filename, "detail": reason, "is_held": is_held}


def _append_step_summary(skipped: list[dict], unmatched: list[str]) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path and (skipped or unmatched):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("".join(f"- Not called: `{item['workflow']}` ({item['detail']})\n" for item in skipped))
            handle.write("".join(f"- Not called: `{name}` (no changed file matches its paths filter)\n"
                                 for name in unmatched))


def _notify_pr(repo: str, pr: str, token: str, out: dict) -> None:
    """Notify the release PR when follow-up workflows did not start (#555).

    In repos without a PAT, dispatch is the only way to wake follow-up workflows. If none start,
    deploy and sync are skipped entirely, and a log alone goes unnoticed.
    """
    if not (repo and pr and token):
        return
    try:
        github_api.request("POST", f"{github_api.API_ROOT}/repos/{repo}/issues/{pr}/comments",
                           token, {"body": render_failure_comment(out)}, user_agent=USER_AGENT)
        sys.stderr.write("  ℹ️ Reported the failure on the release PR\n")
    except Exception as e:  # a failed notification must not block the release
        sys.stderr.write(f"  ⚠️ Could not comment on the PR: {type(e).__name__}\n")


def render_failure_comment(out: dict, lang: str | None = None) -> str:
    """Not-started notification body: title > guidance > failure table > what to check. Language from version.yml options.language (#769)"""
    lines = [
        message("dispatch.comment.title", lang),
        "",
        message("dispatch.comment.intro", lang),
        "",
        f"| {message('dispatch.comment.col_workflow', lang)} | {message('dispatch.comment.col_reason', lang)} |",
        "|---|---|",
    ]
    for item in [*out.get("failed", []), *out.get("skipped", [])]:
        lines.append(f"| `{item['workflow']}` | {item['detail']} |")
    lines += [
        "",
        message("dispatch.comment.check_heading", lang),
        message("dispatch.comment.check_permissions", lang),
        message("dispatch.comment.check_manual_run", lang),
    ]
    return "\n".join(lines)


def _log(out: dict) -> None:
    """Write the result to stderr in plain words so it reads directly in the Actions log."""
    w = sys.stderr.write
    for item in out.get("dispatched", []):
        w(f"  ✅ Triggered: {item['workflow']}\n")
    for item in out.get("skipped", []):
        w(f"  ⏭️ Not called: {item['workflow']} ({item['detail']})\n")
    for name in out.get("unmatched", []):
        w(f"  ⏭️ Not called: {name} (no changed file matches its paths filter)\n")
    for item in out.get("failed", []):
        w(f"  ⚠️ Trigger failed: {item['workflow']} ({item['detail']})\n")
    for name in out.get("unreachable", []):
        w(f"  ⚠️ Cannot trigger (no workflow_dispatch, or triggers unreadable): {name}\n")
        w("     Without a PAT this workflow does not run automatically after a release.\n")
    w(f"{out.get('summary', '')}\n")


def cmd_scan(args) -> int:
    result = _scan_release(args)
    result["ok"] = True
    result["summary"] = f"{len(result['targets'])} to trigger / {len(result['unreachable'])} cannot be triggered"
    result["next"] = "dispatch" if result["targets"] else None
    print(json.dumps(result, ensure_ascii=False))
    return 0


def cmd_dispatch(args) -> int:
    token = os.environ.get("GITHUB_TOKEN", "")
    found = _scan_release(args)
    dispatched, failed = [], []

    if not token:
        out = {"ok": False, "code": "missing_token", "dispatched": [], "failed": [],
               "unreachable": found["unreachable"],
               "summary": "No GITHUB_TOKEN, follow-up workflows were not triggered", "next": None}
        _log(out)
        print(json.dumps(out, ensure_ascii=False))
        return 0  # the release is already done — do not block the pipeline with a failure here

    states = _workflow_states(args.repo, token)
    skipped, turned_off_by_inactivity = [], []
    for filename in found["targets"]:
        state = states.get(filename)
        if state == STATE_TURNED_OFF_BY_PERSON:
            skipped.append(_skipped_entry(filename))
        elif state == STATE_TURNED_OFF_BY_INACTIVITY:
            turned_off_by_inactivity.append({"workflow": filename, "detail": INACTIVITY_DETAIL})
        else:
            ok, detail = _dispatch_one(args.repo, token, filename, args.branch)
            (dispatched if ok else failed).append({"workflow": filename, "detail": detail})
    failed += turned_off_by_inactivity

    out = {
        "ok": not failed,
        "dispatched": dispatched,
        "failed": failed,
        "skipped": skipped,
        "unreachable": found["unreachable"],
        "unmatched": found["unmatched"],
        "summary": f"{len(dispatched)} triggered / {len(failed)} failed / {len(skipped)} turned off / {len(found['unreachable'])} cannot be triggered",
        "next": None,
    }
    # Human-readable logs go to stderr — keeps the contract that stdout is one JSON line.
    _log(out)
    _append_step_summary(skipped, found["unmatched"])
    # Nothing started (and not by the owner's hold), or GitHub turned one off: do not pass silently
    is_nothing_started = not dispatched and (failed or any(not item["is_held"] for item in skipped))
    if is_nothing_started or turned_off_by_inactivity:
        _notify_pr(args.repo, os.environ.get("PR_NUMBER", ""), token, out)
    print(json.dumps(out, ensure_ascii=False))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="dispatch_downstream")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="find follow-up workflows to wake (no network)")
    p_scan.add_argument("--branch", required=True, help="base branch (e.g. main)")
    p_scan.add_argument("--skip-woken-by", default="", help="leave out workflows that follow this workflow through workflow_run")

    p_dispatch = sub.add_parser("dispatch", help="scan, then trigger workflow_dispatch")
    p_dispatch.add_argument("--repo", required=True, help="owner/name")
    p_dispatch.add_argument("--branch", required=True, help="base branch (e.g. main)")
    p_dispatch.add_argument("--skip-woken-by", default="", help="leave out workflows that follow this workflow through workflow_run")

    for command_parser in (p_scan, p_dispatch):
        command_parser.add_argument("--changed-base", default="", help="base branch commit before the release")
        command_parser.add_argument("--changed-head", default="", help="last released commit")
        command_parser.add_argument("--release-commit", default="", help="version bump commit made by the release")

    args = parser.parse_args(argv)
    if args.command == "scan":
        return cmd_scan(args)
    if args.command == "dispatch":
        return cmd_dispatch(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
