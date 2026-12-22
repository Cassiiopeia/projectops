#!/usr/bin/env python3
"""disk_cli: pro-disk-cleanup fact-gathering and delete-gate CLI — the agent decides, output is always JSON (ok·code·summary·next)
extras installs only its own folder, so no scripts/common (standard library only); delete commands only plan without --yes
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from disk import (catalog, cleaners, discovery, docker_cleanup, generated, guard, launch_clean, orchestra_tasks,  # noqa: E402
                  removal, scan_report, settings, sizes, worktrees)
from disk.processes import ProcessSnapshot  # noqa: E402
from disk.json_arguments import (BadArgumentsExit, JsonArgumentParser, bad_args_response,  # noqa: E402
                                 render_fields, split_output_options)


# --field / --fields of this run (set by main, read by emit)
_output_fields = None


def emit(payload: dict) -> int:
    payload.setdefault("ok", True)
    payload.setdefault("code", "ok" if payload["ok"] else "error")
    payload.setdefault("summary", None)
    payload.setdefault("next", None)
    if _output_fields is not None and payload["ok"]:
        text, is_found = render_fields(payload, _output_fields)
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
        return 0 if is_found else 1
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()
    return 0 if payload["ok"] else 1


# Subcommands: parse input > call module > result + next

def cmd_free(_args) -> dict:
    space = sizes.free_space()
    return {"free_space": space, "summary": f"{space['free_gb']} GB free ({space['used_percent']}% used)"}


def cmd_scan(args) -> dict:
    roots, source = settings.worktree_roots(args.roots)
    report = scan_report.build(roots, settings.idle_hours(args.idle_hours), args.skip_worktrees, args.max_seconds)
    return {**report, "roots_source": source}


def cmd_largest(args) -> dict:
    rows = discovery.find_largest(args.limit, args.max_seconds)
    unclassified = [row for row in rows if row["relation"] == "unclassified" and not row["is_cloud_sync"]]
    return {"largest": rows, "unclassified_count": len(unclassified),
            "summary": f"{len(rows)} folders over 0.5 GB under home, {len(unclassified)} not in the known list",
            "next": "judge each unclassified folder by name and contents; clear only what the user names"}


def _search(args) -> tuple[list[Path], str, str | None]:
    """(search roots, where they came from, why nothing can be found there)"""
    roots, source = settings.worktree_roots(args.roots)
    missing = None
    if not worktrees.find_main_repositories(roots):
        missing = (f"No git repository found under {', '.join(str(root) for root in roots)}. Nothing was checked: "
                   "pass --roots <folder that holds your repositories or worktrees>")
    return roots, source, missing


def _scope_of(worktree: str, roots: list[Path], source: str) -> list[Path] | None:
    """--roots limits to what is inside it: the folders of this worktree that are in scope (empty: none, None: all)"""
    if source != "flag":
        return None
    path = Path(worktree).resolve()
    limits = [root.resolve() for root in roots]
    if any(path == limit or limit in path.parents for limit in limits):
        return None
    return [limit for limit in limits if path in limit.parents]


def cmd_worktrees(args) -> dict:
    roots, source, missing = _search(args)
    tasks = orchestra_tasks.live_tasks()
    facts = []
    for item in worktrees.collect(roots, settings.idle_hours(args.idle_hours), args.with_size):
        if (item["is_main"] and not args.include_main) or _scope_of(item["path"], roots, source) == []:
            continue
        item["orchestra"] = orchestra_tasks.tasks_of(item["path"], item["repository"], item["issue_number"], tasks)
        facts.append(item)
    numbers = sorted({(item["repository"], item["issue_number"]) for item in facts if item.get("issue_number")},
                     key=lambda pair: (pair[0] or "", pair[1]))
    held = sum(1 for item in facts if item["orchestra"])
    return {"roots": [str(root) for root in roots], "roots_source": source, "worktrees": facts,
            "issues_to_check": [{"repository": repository, "issue_number": number} for repository, number in numbers],
            "summary": missing or (f"{len(facts)} worktrees, {len(numbers)} linked issues to check"
                                   + (f"; {held} belong to a live orchestra task (keep them)" if held else "")),
            "next": "pro-github get-issue for each issues_to_check entry, then remove-worktree PATH --closed-issue N"}


def _generated_candidates(args) -> tuple[list[dict], list[dict], str | None]:
    roots, source, missing = _search(args)
    idle = settings.idle_hours(args.idle_hours)
    snapshot = ProcessSnapshot()
    tasks = orchestra_tasks.live_tasks()
    candidates, skipped_worktrees = [], []
    for item in worktrees.collect(roots, idle, should_measure_size=False, snapshot=snapshot):
        if (item["is_main"] and not args.include_main) or item.get("is_missing"):
            continue
        scope = _scope_of(item["path"], roots, source)
        if scope == []:
            skipped_worktrees.append({"path": item["path"], "skip_reason": "outside_roots"})
            continue
        if item.get("is_in_use"):
            skipped_worktrees.append({"path": item["path"], "skip_reason": "in_use", "in_use_by": item["in_use_by"]})
            continue
        worktree = Path(item["path"])
        held_by = orchestra_tasks.tasks_of(item["path"], item["repository"], item["issue_number"], tasks)
        for folder in generated.find_generated_folders(worktree):
            if scope and not any(limit == folder or limit in folder.parents for limit in scope):
                continue
            row = generated.describe_folder(worktree, folder, idle, snapshot.users_of(folder))
            if held_by and not args.include_orchestra:
                row["skip_reason"] = row["skip_reason"] or "orchestra_task"
            candidates.append({**row, "worktree": item["path"], "orchestra": held_by})
    return sorted(candidates, key=lambda row: -row["freeable_bytes"]), skipped_worktrees, missing


def _totals(rows: list[dict]) -> tuple[float, str]:
    """(GB deleting them gives back, words for the part that is shared and stays used)"""
    freeable = sum(row["freeable_bytes"] for row in rows)
    shared = sizes.to_gigabytes(sum(row["size_bytes"] for row in rows) - freeable)
    words = f"; another {shared} GB is shared (clones or hard links) and would not come back" if shared else ""
    return sizes.to_gigabytes(freeable), words


def cmd_generated(args) -> dict:
    candidates, skipped_worktrees, missing = _generated_candidates(args)
    reclaimable = [row for row in candidates if not row["skip_reason"]]
    total, shared = _totals(reclaimable)
    held = sum(1 for row in candidates if row["skip_reason"] == "orchestra_task")
    return {"candidates": candidates, "skipped_worktrees": skipped_worktrees, "reclaimable_gb": total,
            "summary": missing or (f"{len(reclaimable)} of {len(candidates)} build-output folders can go (frees {total} GB{shared})"
                                   + (f"; {held} kept for live orchestra tasks" if held else "")),
            "next": "clear-generated --yes"}


def cmd_clear_generated(args) -> dict:
    candidates, skipped_worktrees, missing = _generated_candidates(args)
    results = {"skipped_worktrees": skipped_worktrees, "removed": [], "refused": []}
    chosen = [row for row in candidates if not row["skip_reason"]]
    if not args.yes:
        total, shared = _totals(chosen)
        return {**results, "code": "dry_run", "planned": chosen, "planned_gb": total,
                "skipped": [row for row in candidates if row["skip_reason"]],
                "summary": missing or f"{len(chosen)} folders would be removed (frees {total} GB{shared}). Re-run with --yes"}
    free_before = sizes.free_bytes()
    for row in chosen:
        outcome = guard.remove_tree(row["path"], Path(row["worktree"]))
        results["removed" if outcome["removed"] else "refused"].append(outcome)
    freed = sizes.to_gigabytes(max(sizes.free_bytes() - free_before, 0))
    return {**results, "ok": not results["refused"], "code": "cleaned", "freed_gb": freed,
            "kept": [row for row in candidates if row["skip_reason"]],
            "summary": missing or (f"Removed {len(results['removed'])} folders, freed {freed} GB; "
                                   f"{len(candidates) - len(chosen)} kept (tracked, recent, in use or orchestra task)")}


def cmd_remove_worktree(args) -> dict:
    return removal.remove(args.path, args.closed_issue, args.approved_stale, settings.idle_hours(args.idle_hours),
                          settings.backup_root(args.backup_dir), args.yes, args.skip_large_untracked,
                          args.include_orchestra)


def _location_or_failure(key: str, kinds: tuple[str, ...]) -> tuple[catalog.Location | None, dict | None]:
    location = catalog.find(key)
    if location and location.kind in kinds:
        return location, None
    valid = [item.key for item in catalog.locations() if item.kind in kinds]
    return None, {"ok": False, "code": "unknown_location", "valid_keys": valid,
                  "summary": f"`{key}` is not a {'/'.join(kinds)} location on this OS"}


def cmd_aged(args) -> dict:
    location, failure = _location_or_failure(args.key, ("aged",))
    if failure:
        return failure
    snapshot = ProcessSnapshot()
    candidates = cleaners.aged_candidates(location, args.older_than_days, snapshot)
    result = cleaners.delete_candidates(candidates, location.path, args.yes)
    return {**result, "location": location.key, "tier": location.tier, "older_than_days": args.older_than_days,
            "running_builds": snapshot.is_running("xcodebuild", "XCBBuildService", "GradleDaemon")}


def cmd_plugin_versions(args) -> dict:
    location, failure = _location_or_failure(args.key, ("plugin-versions",))
    if failure:
        return failure

    candidates = cleaners.plugin_version_candidates(location, args.max_seconds)
    result = cleaners.delete_candidates(candidates, location.path, args.yes)
    return {
        **result,
        "location": location.key,
        "tier": location.tier,
        "note": location.note,
    }


def cmd_tool(args) -> dict:
    location, failure = _location_or_failure(args.key, ("tool",))
    if failure:
        return failure
    return {**cleaners.run_tool(location, args.yes), "location": location.key, "tier": location.tier}


def cmd_browser(args) -> dict:
    return launch_clean.run(args.yes, args.list_path)


def cmd_docker(args) -> dict:
    if not (args.volumes or args.images or args.containers):
        return docker_cleanup.facts()
    return docker_cleanup.clean(args.volumes, args.images, args.containers or [], args.yes)


def build_parser() -> JsonArgumentParser:
    parser = JsonArgumentParser(prog="disk_cli.py", description="Find and clear reclaimable disk space safely")
    commands = parser.add_subparsers(dest="command", required=True, parser_class=JsonArgumentParser)

    def with_roots(sub):
        sub.add_argument("--roots", nargs="+", help="folders to search for repositories and worktrees")
        sub.add_argument("--idle-hours", type=float, help="keep anything touched within this many hours (default 2)")
        return sub

    commands.add_parser("free").set_defaults(handler=cmd_free)
    scan = with_roots(commands.add_parser("scan"))
    scan.add_argument("--skip-worktrees", action="store_true")
    scan.add_argument("--max-seconds", type=int, default=sizes.FOLDER_MEASURE_SECONDS)
    scan.set_defaults(handler=cmd_scan)
    largest = commands.add_parser("largest")
    largest.add_argument("--limit", type=int, default=40)
    largest.add_argument("--max-seconds", type=int, default=sizes.FOLDER_MEASURE_SECONDS)
    largest.set_defaults(handler=cmd_largest)
    listing = with_roots(commands.add_parser("worktrees"))
    listing.add_argument("--with-size", action="store_true")
    listing.add_argument("--include-main", action="store_true")
    listing.set_defaults(handler=cmd_worktrees)
    for name, handler in (("generated", cmd_generated), ("clear-generated", cmd_clear_generated)):
        sub = with_roots(commands.add_parser(name))
        sub.add_argument("--include-main", action="store_true", help="also main checkouts, not only worktrees")
        if name == "clear-generated":
            sub.add_argument("--yes", action="store_true")
        sub.add_argument("--include-orchestra", action="store_true", help="also worktrees of live orchestra tasks")
        sub.set_defaults(handler=handler)
    remove = commands.add_parser("remove-worktree")
    remove.add_argument("path")
    remove.add_argument("--closed-issue", type=int, help="issue number confirmed closed on GitHub")
    remove.add_argument("--approved-stale", action="store_true", help="the user named this open-issue worktree")
    remove.add_argument("--idle-hours", type=float)
    remove.add_argument("--backup-dir")
    remove.add_argument("--skip-large-untracked", action="store_true")
    remove.add_argument("--include-orchestra", action="store_true", help="the user named a worktree a live task still has")
    remove.add_argument("--yes", action="store_true")
    remove.set_defaults(handler=cmd_remove_worktree)
    aged = commands.add_parser("aged")
    aged.add_argument("key")
    aged.add_argument("--older-than-days", type=float, required=True)
    aged.add_argument("--yes", action="store_true")
    aged.set_defaults(handler=cmd_aged)
    plugin_versions = commands.add_parser("plugin-versions", help="Remove old plugin versions, keeping the newest two per plugin")
    plugin_versions.add_argument("key")
    plugin_versions.add_argument("--yes", action="store_true")
    # None: default limit per version folder; a number: one budget shared by every folder (float, e.g. 0.05)
    plugin_versions.add_argument("--max-seconds", type=float, default=None)
    plugin_versions.set_defaults(handler=cmd_plugin_versions)
    tool = commands.add_parser("tool")
    tool.add_argument("key")
    tool.add_argument("--yes", action="store_true")
    tool.set_defaults(handler=cmd_tool)
    browser = commands.add_parser("browser")
    browser.add_argument("--yes", action="store_true", help="the user read the dry-run list and said yes; never set it on your own")
    browser.add_argument("--list", dest="list_path", help="full_list of the dry run")
    browser.set_defaults(handler=cmd_browser)
    docker = commands.add_parser("docker")
    docker.add_argument("--volumes", action="store_true", help="unused volumes, listed before anything else is removed")
    docker.add_argument("--images", action="store_true", help="unused images and build cache")
    docker.add_argument("--containers", nargs="+", help="stopped containers to remove, by name")
    docker.add_argument("--yes", action="store_true")
    docker.set_defaults(handler=cmd_docker)
    return parser


def main(argv: list[str] | None = None) -> int:
    global _output_fields
    argv, _output_fields = split_output_options(list(sys.argv[1:] if argv is None else argv))
    try:
        args = build_parser().parse_args(argv)
    except BadArgumentsExit as error:
        return emit(bad_args_response(error))
    try:
        return emit(args.handler(args))
    except KeyboardInterrupt:
        return emit({"ok": False, "code": "interrupted", "summary": "Stopped by the user"})


if __name__ == "__main__":
    sys.exit(main())
