"""What `clean` may take from the launch folder. Everything not named here is never offered.

Inside a browser profile only folders with these exact names are sized or removed; no file in a profile is opened,
so sign-in data (cookies, storage, service workers, Login Data, Preferences) cannot be reached.
"""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

from common import projectops_paths as paths
from common import reclaim
from common.upload_record import uploaded_hashes
from pro_launch.runtime import procs

# Downloaded by the browser into the profile root, the same copy in every profile
COMPONENT_NAMES = (
    "SODA", "SODALanguagePacks", "Safe Browsing", "WasmTtsEngine", "optimization_guide_model_store",
    "OptGuideOnDeviceModel", "component_crx_cache", "extensions_crx_cache", "TranslateKit", "ActorSafetyLists",
    "ZxcvbnData", "hyphen-data", "OnDeviceHeadSuggestModel", "CertificateRevocation",
)
# Page, code and shader caches; in the profile root and in Default / Profile N
PAGE_CACHE_NAMES = ("Cache", "Code Cache", "GPUCache", "GPUPersistentCache", "DawnCache", "DawnGraphiteCache",
                    "DawnWebGPUCache", "GrShaderCache", "GraphiteDawnCache", "ShaderCache")
CAPTURE_FOLDER_NAMES = ("shots", "recordings")
SCRATCH_FOLDER_NAME = "_scratch"
YOUNGEST_OFFERED_SECONDS = 24 * 60 * 60

COMPONENT_REASON = "browser component, downloaded again when the browser needs it"
PAGE_CACHE_REASON = "page or shader cache, rebuilt on the next visit"
SCRATCH_REASON = "ended scratch session: nothing in it changed for 24 h and no browser runs on its profile"
CAPTURE_REASON = "capture already uploaded to an issue (same sha256 in the upload record), older than 24 h"
UNRECORDED_REASON = "capture with no upload record: listed only"


def idle_skip_reason(profile: Path, commands: dict | None) -> str | None:
    """None only when it is proven that no browser uses the profile"""
    if commands is None:
        return "cannot_read_processes"
    spellings = {profile, Path(os.path.realpath(profile))}
    if any(paths.is_browser_profile_in_use(spelling, commands) for spelling in spellings):
        return "browser_running_or_live_lock"
    return None


def survey(launch: Path) -> dict:
    """{offered, listed_only, skipped, profiles}: what may go now, what is only shown, what is left alone and why"""
    commands = procs.process_commands()
    offered, skipped, profiles = [], [], []
    scratch_age = _scratch_ages(launch)
    for profile in paths.browser_profile_folders(launch):
        name = profile.relative_to(launch).as_posix().removesuffix("/.browser-profile")
        why = idle_skip_reason(profile, commands) or _young_scratch(profile, launch, scratch_age)
        found = [] if why else _cache_items(profile, launch)
        offered += found
        if why:
            skipped.append({"path": name, "why": why})
        profiles.append({"profile": name, "size_mb": reclaim.megabytes(reclaim.measure(profile)[0]),
                         "removable_mb": reclaim.megabytes(sum(entry["bytes"] for entry in found)), "skip_reason": why})
    captured, unrecorded = _capture_items(launch, scratch_age, commands)
    return {"offered": offered + captured, "listed_only": unrecorded, "skipped": skipped,
            "profiles": sorted(profiles, key=lambda row: -row["size_mb"])}


def _cache_items(profile: Path, launch: Path) -> list[dict]:
    pages = [profile, profile / "Default", *profile.glob("Profile *")]
    wanted = [(profile / name, COMPONENT_REASON) for name in COMPONENT_NAMES]
    wanted += [(base / name, PAGE_CACHE_REASON) for base in pages for name in PAGE_CACHE_NAMES]
    return [reclaim.item(folder, launch, reason) for folder, reason in wanted
            if folder.is_dir() and reclaim.is_plainly_inside(folder, launch)]


def _scratch_ages(launch: Path) -> dict[str, float]:
    """scratch bucket name > seconds since anything in it changed"""
    buckets = (launch / SCRATCH_FOLDER_NAME).glob("*")
    return {bucket.name: time.time() - reclaim.measure(bucket)[1] for bucket in buckets if bucket.is_dir()}


def _young_scratch(path: Path, launch: Path, ages: dict[str, float]) -> str | None:
    parts = path.relative_to(launch).parts
    if parts[0] == SCRATCH_FOLDER_NAME and ages.get(parts[1], 0) < YOUNGEST_OFFERED_SECONDS:
        return "scratch_session_changed_within_24h"
    return None


def _capture_items(launch: Path, scratch_age: dict[str, float], commands: dict | None) -> tuple[list[dict], list[dict]]:
    """Captures and scratch logs: offered when the session ended or the file is on an issue, else only listed"""
    uploaded = uploaded_hashes()
    offered, unrecorded = [], []
    buckets = [*launch.glob("*"), *(launch / SCRATCH_FOLDER_NAME).glob("*")]
    for bucket in buckets:
        if not bucket.is_dir() or bucket.name == SCRATCH_FOLDER_NAME:
            continue
        files = [file for name in CAPTURE_FOLDER_NAMES for file in (bucket / name).rglob("*")]
        is_scratch = bucket.parent.name == SCRATCH_FOLDER_NAME
        is_ended = (is_scratch and scratch_age.get(bucket.name, 0) >= YOUNGEST_OFFERED_SECONDS
                    and idle_skip_reason(bucket / ".browser-profile", commands) is None)
        if is_scratch:
            files += bucket.glob("*.log")
        for file in files:
            if not file.is_file() or not reclaim.is_plainly_inside(file, launch):
                continue
            if is_ended:
                offered.append(reclaim.item(file, launch, SCRATCH_REASON))
            elif is_scratch and scratch_age.get(bucket.name, 0) < YOUNGEST_OFFERED_SECONDS:
                continue
            elif _is_old_upload(file, uploaded):
                offered.append(reclaim.item(file, launch, CAPTURE_REASON))
            else:
                unrecorded.append(reclaim.item(file, launch, UNRECORDED_REASON))
    return offered, unrecorded


def _is_old_upload(file: Path, uploaded: set[str]) -> bool:
    if not uploaded or time.time() - file.stat().st_mtime < YOUNGEST_OFFERED_SECONDS:
        return False
    try:
        return hashlib.sha256(file.read_bytes()).hexdigest() in uploaded
    except OSError:
        return False
