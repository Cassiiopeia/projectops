"""`clean` — give back the disk the launch folder takes, without touching what a person signed in to.

Dry run by default: it writes a list file. Removal takes that file and only removes what it holds and what the
rules (clean_rules) still offer at that moment.
"""
from __future__ import annotations

import os
from pathlib import Path

from common import projectops_paths as paths
from common import reclaim

from pro_launch import clean_rules
from pro_launch.registry import Command
from pro_launch.runtime import procs
from pro_launch.runtime.output import out

LIST_SCOPE = "launch"
LARGEST_PROFILE_COUNT = 15


def _dry_run(launch: Path) -> dict:
    found = clean_rules.survey(launch)
    list_path = reclaim.write_list(paths.temp_dir("launch"), LIST_SCOPE, launch, found["offered"],
                                   found["listed_only"], found["skipped"])
    removable = sum(entry["bytes"] for entry in found["offered"])
    total = reclaim.measure(launch)[0]
    return {
        "ok": True, "code": "dry_run", "folder": str(launch), "total_mb": reclaim.megabytes(total),
        "removable_mb": reclaim.megabytes(removable), "offered": reclaim.by_reason(found["offered"]),
        "listed_only": reclaim.by_reason(found["listed_only"]), "skipped": found["skipped"],
        "profile_count": len(found["profiles"]), "largest": found["profiles"][:LARGEST_PROFILE_COUNT],
        "full_list": str(list_path),
        "summary": f"{reclaim.megabytes(removable):.0f} MB of {reclaim.megabytes(total):.0f} MB could go; nothing was removed",
        "next": "show the list to the user; only after they read it and said yes in this conversation: "
                f"clean --apply --yes --list {list_path}",
    }


def _apply(launch: Path, list_path: str) -> dict:
    entries, problem = reclaim.read_list(Path(list_path), LIST_SCOPE, launch)
    if problem:
        return {"ok": False, "code": problem, "summary": f"{list_path} cannot be used ({problem}); nothing was removed",
                "next": "clean"}

    def is_still_idle(path: Path) -> bool:
        for parent in path.parents:
            if parent.name == ".browser-profile" or parent.parent.name == "browser-profiles":
                return clean_rules.idle_skip_reason(parent, procs.process_commands()) is None
        return True

    before = reclaim.measure(launch)[0]
    removed, skipped = reclaim.remove_listed(entries, clean_rules.survey(launch)["offered"], launch,
                                             paths.prepare_log_dir("launch"), is_still_idle)
    after = reclaim.measure(launch)[0]
    freed = reclaim.megabytes(sum(entry["bytes"] for entry in removed))
    return {"ok": True, "code": "partial" if skipped else "cleaned", "removed_count": len(removed), "freed_mb": freed,
            "before_mb": reclaim.megabytes(before), "after_mb": reclaim.megabytes(after), "skipped": skipped,
            "summary": f"removed {len(removed)} paths, {freed:.0f} MB; {len(skipped)} skipped"}


def cmd_clean(args) -> int:
    if args.apply and not (args.yes and args.list_path):
        return out({"ok": False, "code": "confirm_required",
                    "summary": "--apply needs --yes and --list <full_list of the dry run the user accepted>", "next": "clean"})
    launch = paths.work_dir("launch", should_migrate=False)
    if not os.path.isdir(launch):
        return out({"ok": True, "code": "nothing_to_clean", "summary": "there is no launch folder yet"})
    return out(_apply(launch, args.list_path) if args.apply else _dry_run(launch))


def configure(p) -> None:
    p.add_argument("--apply", action="store_true", help="Remove what a dry-run list holds (needs --yes and --list)")
    p.add_argument("--yes", action="store_true", help="The user read the list and said yes; never set it on your own")
    p.add_argument("--list", dest="list_path", help="full_list of the dry run (usable for one hour)")


COMMANDS = [
    Command(name="clean", help="Launch folder: list browser caches, components and old captures; remove after a yes",
            run=cmd_clean, configure=configure),
]
