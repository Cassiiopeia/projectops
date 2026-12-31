"""`gc` and `keep`: list what old runs no longer need, remove only a list the user accepted, or keep a run for good"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import build_outputs, gc, reclaim, run_lookup, store
from .run_context import RunContext, in_run
from .projectops_paths import prepare_log_dir, temp_dir, work_dir

LIST_SCOPE = "orchestra"


def cmd_gc(args) -> dict:
    root = work_dir(store.SKILL_FOLDER_NAME, should_migrate=False)
    if not root.is_dir():
        return {"ok": True, "code": "nothing_to_clean", "summary": "there is no orchestra folder yet", "next": None}
    if args.is_apply:
        if not (args.is_confirmed and args.list_path):
            return {"ok": False, "code": "confirm_required",
                    "summary": "--apply needs --yes and --list <full_list of the dry run the user accepted>", "next": "gc"}
        return _apply(root, args.list_path, set(args.closed_issues))
    found = gc.survey(root, set(args.closed_issues))
    list_path = reclaim.write_list(temp_dir(store.SKILL_FOLDER_NAME), LIST_SCOPE, root, found["offered"],
                                   found["listed_only"], found["skipped"])
    total = reclaim.measure(root)[0]
    removable = sum(entry["bytes"] for entry in found["offered"])
    issue_flags = "".join(f" --closed-issue {number}" for number in args.closed_issues)
    return {"ok": True, "code": "dry_run", "folder": str(root), "total_mb": reclaim.megabytes(total),
            "removable_mb": reclaim.megabytes(removable), "offered": reclaim.by_reason(found["offered"]),
            "listed_only": reclaim.by_reason(found["listed_only"]), "skipped": found["skipped"], "full_list": str(list_path),
            "summary": f"{reclaim.megabytes(removable)} MB of {reclaim.megabytes(total)} MB could go; nothing was removed",
            "next": "show the list to the user; only after they read it and said yes in this conversation: "
                    f"gc --apply --yes --list {list_path}{issue_flags}"}


def cmd_clean_builds(args) -> dict:
    """Lists the build output of verified tasks; --apply removes exactly what it lists now"""
    def execute(context: RunContext) -> dict:
        entries = build_outputs.removable(context.run)
        if args.is_apply:
            entries = build_outputs.remove(context.run, entries)
        megabytes = reclaim.megabytes(sum(entry["bytes"] for entry in entries))
        verb = "removed" if args.is_apply else "can be removed"
        return {"ok": True, "code": "removed" if args.is_apply else "dry_run", "entries": entries,
                "summary": f"{megabytes} MB of build output {verb}",
                "next": None if args.is_apply or not entries else f"clean-builds --run {context.run_id} --apply"}

    return in_run(args, execute)


def _apply(root: Path, list_path: str, closed_issues: set) -> dict:
    entries, problem = reclaim.read_list(Path(list_path), LIST_SCOPE, root)
    if problem:
        return {"ok": False, "code": problem, "summary": f"{list_path} cannot be used ({problem}); nothing was removed",
                "next": "gc"}
    offered_now = gc.survey(root, closed_issues)["offered"]
    listed = {entry["path"] for entry in entries}
    for entry in offered_now:
        if entry["path"] in listed and entry["reason"] == gc.OLD_REASON:
            gc.write_summary((root / entry["path"]).parent)

    def is_still_closed(path: Path) -> bool:
        return gc.closed_seconds_ago(path.parent) is not None

    before = reclaim.measure(root)[0]
    removed, skipped = reclaim.remove_listed(entries, offered_now, root, prepare_log_dir(store.SKILL_FOLDER_NAME),
                                             is_still_closed)
    after = reclaim.measure(root)[0]
    return {"ok": True, "code": "partial" if skipped else "cleaned", "removed_count": len(removed), "skipped": skipped,
            "before_mb": reclaim.megabytes(before), "after_mb": reclaim.megabytes(after),
            "summary": f"removed {len(removed)} paths; {len(skipped)} skipped", "next": None}


def cmd_keep(args) -> dict:
    matches = [record for record in run_lookup.all_runs() if args.run_name in (record.run_id, record.name)]
    if len(matches) != 1:
        return {"ok": False, "code": "run_not_found", "summary": f"{len(matches)} runs match {args.run_name}",
                "next": "find"}
    marker = matches[0].path / gc.KEEP_FILE_NAME
    if args.is_removed:
        marker.unlink(missing_ok=True)
    else:
        marker.write_text("kept by the user: gc never removes anything of this run\n", encoding="utf-8")
    state = "no longer kept" if args.is_removed else "kept"
    return {"ok": True, "code": "ok", "summary": f"run {matches[0].run_id} is {state}", "next": None}


def register(commands_parser, common: argparse.ArgumentParser) -> None:
    clean = commands_parser.add_parser("gc", parents=[common],
                                       help="list what closed runs no longer need; remove an accepted list")
    clean.add_argument("--closed-issue", dest="closed_issues", type=int, action="append", default=[],
                       help="an issue number you checked is closed (repeat); runs naming other issues are kept")
    clean.add_argument("--apply", dest="is_apply", action="store_true", help="remove what a dry-run list holds")
    clean.add_argument("--yes", dest="is_confirmed", action="store_true",
                       help="the user read the list and said yes; never set it on your own")
    clean.add_argument("--list", dest="list_path", help="full_list of the dry run (usable for one hour)")
    clean.set_defaults(handler=cmd_gc)

    builds = commands_parser.add_parser("clean-builds", parents=[common],
                                        help="list (or --apply remove) the build output of verified tasks of a run")
    builds.add_argument("--run", help="run id (default: the current run)")
    builds.add_argument("--apply", dest="is_apply", action="store_true", help="remove what is listed")
    builds.set_defaults(handler=cmd_clean_builds)

    keep = commands_parser.add_parser("keep", parents=[common], help="keep a run: gc never removes anything of it")
    keep.add_argument("run_name", help="run name or id")
    keep.add_argument("--remove", dest="is_removed", action="store_true", help="stop keeping it")
    keep.set_defaults(handler=cmd_keep)
