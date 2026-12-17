"""`clean` — give back the disk that browser profiles take, without touching what a person signed in to.

Removes only folders from two fixed name lists (components the browser downloads again, page caches) inside
profiles that no browser is using. Profiles themselves, cookies, storage, service workers and extensions stay.
Dry run by default; no file inside a profile is opened.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

from common import projectops_paths as paths

from pro_launch.registry import Command
from pro_launch.runtime.output import out

# Downloaded by the browser into the profile root, the same copy in every profile
COMPONENT_NAMES = (
    "SODA", "SODALanguagePacks", "Safe Browsing", "WasmTtsEngine", "optimization_guide_model_store",
    "OptGuideOnDeviceModel", "component_crx_cache", "extensions_crx_cache", "TranslateKit", "ActorSafetyLists",
    "ZxcvbnData", "hyphen-data", "OnDeviceHeadSuggestModel", "CertificateRevocation",
)
# Rebuilt from pages; found in the profile root and in Default / Profile N
PAGE_CACHE_NAMES = ("Cache", "Code Cache", "GPUCache", "GPUPersistentCache", "DawnCache", "DawnGraphiteCache",
                    "DawnWebGPUCache", "GrShaderCache", "GraphiteDawnCache", "ShaderCache")
KIND_REASONS = {
    "component": "browser component, downloaded again when the browser needs it",
    "page_cache": "page cache, rebuilt on the next visit",
}
LARGEST_PROFILE_COUNT = 15
BYTES_PER_MEGABYTE = 1024 * 1024


def _folder_bytes(folder: Path) -> int:
    """Disk use without following links; files are only stat-ed"""
    total = 0
    for current, _, files in os.walk(folder):
        for name in files:
            try:
                status = os.lstat(os.path.join(current, name))
            except OSError:
                continue
            total += getattr(status, "st_blocks", 0) * 512 or status.st_size
    return total


def _cache_folders(profile: Path) -> list[tuple[str, Path]]:
    """(kind, folder) that may be removed from one profile"""
    pages = [profile, profile / "Default", *profile.glob("Profile *")]
    wanted = [("component", profile / name) for name in COMPONENT_NAMES]
    wanted += [("page_cache", base / name) for base in pages for name in PAGE_CACHE_NAMES]
    return [(kind, folder) for kind, folder in wanted if folder.is_dir() and not folder.is_symlink()]


def _megabytes(byte_count: int) -> float:
    return round(byte_count / BYTES_PER_MEGABYTE, 1)


def survey(launch: Path) -> list[dict]:
    """Every profile with its size, what could go and why not when it is skipped"""
    commands = paths.process_commands()
    profiles = []
    for profile in paths.browser_profile_folders(launch):
        in_use = paths.is_browser_profile_in_use(profile, commands)
        items = [{"path": str(folder.relative_to(profile)), "kind": kind, "bytes": _folder_bytes(folder)}
                 for kind, folder in _cache_folders(profile)]
        name = profile.relative_to(launch).as_posix().removesuffix("/.browser-profile")
        profiles.append({"profile": name, "folder": profile, "bytes": _folder_bytes(profile), "items": items,
                         "skip_reason": "browser_running" if in_use else None})
    return sorted(profiles, key=lambda row: -row["bytes"])


def remove(profiles: list[dict]) -> tuple[dict, list[dict]]:
    """(freed bytes per kind, failures). The first error of a profile ends that profile only"""
    freed = dict.fromkeys(KIND_REASONS, 0)
    failures = []
    for row in profiles:
        if row["skip_reason"]:
            continue
        # A browser may have started since the survey
        if paths.is_browser_profile_in_use(row["folder"], paths.process_commands()):
            row["skip_reason"] = "browser_running"
            continue
        for item in row["items"]:
            try:
                shutil.rmtree(row["folder"] / item["path"])
            except OSError as error:
                failures.append({"profile": row["profile"], "path": item["path"], "error": str(error)})
                break
            freed[item["kind"]] += item["bytes"]
    return freed, failures


def _write_full_list(profiles: list[dict]) -> Path:
    target = paths.temp_dir("launch") / f"clean-{time.strftime('%Y%m%d-%H%M%S')}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    rows = [{**{key: value for key, value in row.items() if key != "folder"}} for row in profiles]
    target.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return target


def cmd_clean(args) -> int:
    if args.apply and not args.yes:
        return out({"ok": False, "code": "confirm_required", "summary": "--apply removes files; add --yes after the "
                    "dry-run list was accepted", "next": "clean"})
    launch = paths.work_dir("launch", should_migrate=False)
    profiles = survey(launch)
    offered = [item for row in profiles if not row["skip_reason"] for item in row["items"]]
    by_kind = {kind: {"folders": sum(1 for item in offered if item["kind"] == kind),
                      "size_mb": _megabytes(sum(item["bytes"] for item in offered if item["kind"] == kind)),
                      "reason": reason} for kind, reason in KIND_REASONS.items()}
    payload = {
        "ok": True, "code": "dry_run", "folder": str(launch), "profile_count": len(profiles),
        "total_mb": _megabytes(sum(row["bytes"] for row in profiles)), "by_kind": by_kind,
        "largest": [{"profile": row["profile"], "size_mb": _megabytes(row["bytes"]),
                     "removable_mb": 0 if row["skip_reason"] else _megabytes(sum(i["bytes"] for i in row["items"])),
                     "skip_reason": row["skip_reason"]} for row in profiles[:LARGEST_PROFILE_COUNT]],
        "full_list": str(_write_full_list(profiles)),
    }
    removable = sum(kind["size_mb"] for kind in by_kind.values())
    if not args.apply:
        payload["summary"] = f"{removable:.0f} MB of {payload['total_mb']:.0f} MB could go; nothing was removed"
        payload["next"] = "show the list to the user; after a yes: clean --apply --yes"
    else:
        freed, failures = remove(profiles)
        payload.update({"code": "partial" if failures else "cleaned", "failures": failures,
                        "freed_mb": {kind: _megabytes(count) for kind, count in freed.items()}})
        payload["summary"] = (f"freed {sum(payload['freed_mb'].values()):.0f} MB, "
                              f"{len(failures)} profile(s) stopped at an error")
    payload["skipped"] = [row["profile"] for row in profiles if row["skip_reason"]]
    return out(payload)


def configure(p) -> None:
    p.add_argument("--apply", action="store_true", help="Remove what the dry run listed (needs --yes)")
    p.add_argument("--yes", action="store_true", help="The user accepted the dry-run list")


COMMANDS = [
    Command(name="clean", help="Browser profile caches and downloaded components: list, then remove after a yes",
            run=cmd_clean, configure=configure),
]
