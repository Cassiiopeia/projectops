"""moved-check: after a server or domain move, list where the old address may remain (read-only).

Looks at the checkout (tracked files and local env files), Actions variables and secrets, and names the places no
command can read. Matching lines are never printed, only file, line and key name: a line can hold a secret."""
from __future__ import annotations

import datetime
import os
import subprocess
from pathlib import Path

from common.emit import emit
from common.gh_client import GitHubAPIError
from pro_github.registry import Command
from pro_github.responses import api_error, missing_pat

# Longest list of matching code lines in the answer
MAX_CODE_HITS = 50
# Places outside the repository that keep their own copy of an address
OUTSIDE_PLACES = (
    "apps already in the stores: the address is inside every build made before the move (release a new build, keep the old one answering)",
    "OAuth consoles (Google, Apple, Kakao and others): redirect URIs, authorized domains, return URLs",
    "Firebase or other app services: authorized domains, links, push and dynamic link settings",
    "payment and webhook settings: callback and notification addresses",
    "store listings: privacy, terms, support and account deletion addresses",
    "DNS, certificates, reverse proxy and uptime monitors",
)


def find_in_checkout(project_root: Path, old: str) -> list[str] | None:
    """Tracked files > "file:line" of every line holding the old address, None outside a git checkout"""
    done = subprocess.run(["git", "-C", str(project_root), "grep", "-n", "-I", "-i", "-F", "-e", old],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode not in (0, 1):
        return None
    return [":".join(line.split(":", 2)[:2]) for line in done.stdout.splitlines()]


def find_in_local_env(project_root: Path, old: str) -> list[str]:
    """.env files (often untracked) > "file: KEY" of every value holding the old address"""
    hits = []
    for folder, folders, files in os.walk(project_root):
        folders[:] = [name for name in folders if name not in (".git", "node_modules", "build", "Pods", ".dart_tool")]
        for name in files:
            if not (name.startswith(".env") or name.endswith(".env")):
                continue
            path = Path(folder) / name
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                key, separator, value = line.partition("=")
                if separator and not line.lstrip().startswith("#") and old.lower() in value.lower():
                    hits.append(f"{path.relative_to(project_root).as_posix()}: {key.strip()}")
    return sorted(hits)


def split_secrets_by_move(secrets: list[dict], moved_on: str) -> tuple[list[str], list[str]]:
    """Secrets > (not changed since the move: suspect, changed on or after it). A secret's value cannot be read back"""
    suspect, changed = [], []
    for secret in secrets:
        updated = (secret.get("updated_at") or "")[:10]
        (changed if updated >= moved_on else suspect).append(f"{secret['name']} (updated {updated or 'unknown'})")
    return suspect, changed


def cmd_moved_check(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    try:
        moved_on = datetime.date.fromisoformat(args.moved_on).isoformat()
    except ValueError:
        return emit({"ok": False, "code": "bad_args", "error": "--moved-on is a date like 2026-01-31"})
    project_root = Path(args.project_root or os.getcwd()).resolve()
    if not project_root.is_dir():
        return emit({"ok": False, "code": "not_found", "error": f"--project-root does not exist: {project_root}"})
    try:
        secrets = api.list_secrets(args.owner, args.repo, pat)
        variables = api.list_variables(args.owner, args.repo, pat)
    except GitHubAPIError as error:
        return api_error(error)

    code_hits = find_in_checkout(project_root, args.old)
    env_hits = find_in_local_env(project_root, args.old)
    variable_hits = sorted(item["name"] for item in variables if args.old.lower() in str(item.get("value", "")).lower())
    suspect, changed = split_secrets_by_move(secrets, moved_on)
    return emit({
        "ok": True, "code": "moved_check", "project_root": str(project_root), "old": args.old, "moved_on": moved_on,
        "checkout": None if code_hits is None else {"count": len(code_hits), "lines": code_hits[:MAX_CODE_HITS]},
        "local_env": env_hits,
        "variables_holding_it": variable_hits,
        "secrets_not_changed_since_move": suspect,
        "secrets_changed_since_move": changed,
        "check_by_hand": list(OUTSIDE_PLACES),
        "summary": (f"{args.old}: {'no git checkout' if code_hits is None else f'{len(code_hits)} line(s) in the checkout'}, "
                    f"{len(env_hits)} local env value(s), {len(variable_hits)} variable(s), "
                    f"{len(suspect)} secret(s) older than the move"),
        "next": f"fix each place, register changed secrets again with `secrets set`, add the old domain to blocked_domains of "
                f".github/config/store-guard.json so a store build holding it stops",
    })


def _configure_moved_check(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("--old", required=True, help="old domain or address, e.g. api.old-example.com")
    parser.add_argument("--moved-on", required=True, help="date of the move (YYYY-MM-DD): older secrets are suspect")
    parser.add_argument("--project-root", default=None, help="checkout to search (default: current folder)")


COMMANDS = [
    Command(name="moved-check", help="after a server or domain move, list where the old address may remain (read-only)",
            run=cmd_moved_check, configure=_configure_moved_check),
]
