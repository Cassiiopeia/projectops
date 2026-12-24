#!/usr/bin/env python3
"""Whether the local App Store screenshots differ from the ones on App Store Connect (read-only).

Usage (from a Fastfile, before deliver): ios_screenshots.py --bundle-id ID --version 1.2.3 --path ios/fastlane/screenshots
Layout: <path>/<locale>/<picture>.png|jpg. Prints one JSON line: {"changed": bool, "reason": str}.
Compared by MD5, which App Store Connect keeps per picture. Any doubt answers changed, so the upload runs as before.
--display-type APP_IPHONE_67 (repeatable) compares only those sets, for an app that keeps other sizes outside the repo.
Keys come from ASC_KEY_ID, ASC_ISSUER_ID and ASC_KEY_PATH.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import asc_client  # noqa: E402

PICTURE_SUFFIXES = (".png", ".jpg", ".jpeg")


def local_checksums(folder: Path) -> dict:
    """locale > Counter of picture MD5"""
    found = {}
    for locale in sorted(path for path in folder.iterdir() if path.is_dir()):
        pictures = [path for path in locale.iterdir() if path.suffix.lower() in PICTURE_SUFFIXES]
        if pictures:
            found[locale.name] = Counter(hashlib.md5(path.read_bytes()).hexdigest() for path in pictures)
    return found


def _version_key(row: dict) -> tuple:
    return tuple(int(part) for part in re.findall(r"\d+", (row.get("attributes") or {}).get("versionString") or "0"))


def pick_version(versions: list, wanted: str) -> dict | None:
    """The version being released, else the highest one: a new version starts with its pictures"""
    exact = [row for row in versions if (row.get("attributes") or {}).get("versionString") == wanted]
    return exact[0] if exact else max(versions, key=_version_key, default=None)


def store_checksums(version_id: str, locales: set, token: str, display_types: set | None = None) -> dict:
    """locale > Counter of MD5 on App Store Connect; a picture that did not finish processing counts as none"""
    found = {}
    rows = asc_client.get_all(f"/v1/appStoreVersions/{version_id}/appStoreVersionLocalizations", {}, token)
    for row in rows:
        locale = (row.get("attributes") or {}).get("locale")
        if locale not in locales:
            continue
        counts = Counter()
        for shot_set in asc_client.get_all(f"/v1/appStoreVersionLocalizations/{row['id']}/appScreenshotSets", {}, token):
            if display_types and (shot_set.get("attributes") or {}).get("screenshotDisplayType") not in display_types:
                continue
            for shot in asc_client.get_all(f"/v1/appScreenshotSets/{shot_set['id']}/appScreenshots", {}, token):
                attributes = shot.get("attributes") or {}
                state = (attributes.get("assetDeliveryState") or {}).get("state")
                counts[attributes.get("sourceFileChecksum") if state == "COMPLETE" else f"unfinished:{shot['id']}"] += 1
        found[locale] = counts
    return found


def compare(local: dict, store: dict) -> list:
    """Locales whose pictures differ"""
    return sorted(locale for locale, counts in local.items() if store.get(locale) != counts)


def check(bundle_id: str, version: str, folder: Path, display_types: set | None = None) -> dict:
    local = local_checksums(folder) if folder.is_dir() else {}
    if not local:
        return {"changed": False, "reason": "no local pictures"}
    token = asc_client.token_from_env()
    if not token:
        return {"changed": True, "reason": "no App Store Connect key, uploading"}
    try:
        app_id = asc_client.find_app_id(bundle_id, token)
        rows = asc_client.get_all(f"/v1/apps/{app_id}/appStoreVersions", {"filter[platform]": "IOS"}, token) if app_id else []
        chosen = pick_version(rows, version)
        if not chosen:
            return {"changed": True, "reason": "no App Store version to compare with, uploading"}
        different = compare(local, store_checksums(chosen["id"], set(local), token, display_types))
    except asc_client.AscError as error:
        return {"changed": True, "reason": f"could not read the store pictures ({error}), uploading"}
    if different:
        return {"changed": True, "reason": f"pictures differ for {', '.join(different)}"}
    return {"changed": False, "reason": f"the same {sum(sum(c.values()) for c in local.values())} picture(s) are on App Store Connect"}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Do the App Store screenshots need an upload")
    parser.add_argument("--bundle-id", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--path", required=True)
    parser.add_argument("--display-type", action="append", help="compare only this screenshot set (repeatable)")
    args = parser.parse_args(argv)
    print(json.dumps(check(args.bundle_id, args.version, Path(args.path), set(args.display_type or ()) or None), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
