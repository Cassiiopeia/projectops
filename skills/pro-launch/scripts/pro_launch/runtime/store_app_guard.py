"""Never overwrite an app a store installed (Play, Galaxy Store, ...) on an Android phone: read the APK's package and the installer of that package on the device.

Installing a build with the store's package id replaces the app the owner uses; a build with another signature is then
removed and reinstalled by flutter run (user data lost). A build of its own package id (flavor, applicationIdSuffix) sits beside it.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from common.proc import sdk_tool

from pro_launch.runtime.android_device import adb

# Installer package names of app stores (pm list packages -i: installer=<name>); sideloaded builds show null, shell or a package installer
STORE_INSTALLER_PACKAGES = (
    "com.android.vending",                 # Google Play
    "com.sec.android.app.samsungapps",     # Galaxy Store
    "com.skt.skaf.A000Z00040",             # ONE store
    "com.amazon.venezia",                  # Amazon Appstore
    "com.huawei.appmarket",                # Huawei AppGallery
    "com.xiaomi.mipicks", "com.xiaomi.market",   # Xiaomi
    "com.heytap.market", "com.oppo.market",      # OPPO
    "com.vivo.appstore",                   # vivo
)
INSTALLER_QUERY_TIMEOUT_SECONDS = 20
AAPT_TIMEOUT_SECONDS = 30
_BADGING_PACKAGE_PATTERN = re.compile(r"^package:\s+name='([^']+)'", re.MULTILINE)
_INSTALLER_LINE_PATTERN = re.compile(r"^package:(\S+)\s+installer=(\S+)", re.MULTILINE)


def apk_package_name(apk_path: Path) -> str | None:
    """Package id inside the APK (aapt2 / aapt dump badging of the newest SDK build-tools). None when no tool answers."""
    for tool_name in ("aapt2", "aapt"):
        tool = _build_tools_tool(tool_name)
        if not tool:
            continue
        try:
            result = subprocess.run([tool, "dump", "badging", str(apk_path)], capture_output=True, text=True,
                                    errors="replace", timeout=AAPT_TIMEOUT_SECONDS)
        except (OSError, subprocess.SubprocessError):
            continue
        found = _BADGING_PACKAGE_PATTERN.search(result.stdout or "")
        if found:
            return found.group(1)
    return None


def installer_of_package(serial: str, package: str) -> str | None:
    """Installer package name of the app on the device. None if the app is not installed, was sideloaded, or adb did not answer."""
    result = adb(serial, "shell", "pm", "list", "packages", "-i", package, timeout=INSTALLER_QUERY_TIMEOUT_SECONDS)
    if not result.is_ok:
        return None
    for name, installer in _INSTALLER_LINE_PATTERN.findall(result.text):
        if name == package and installer != "null":
            return installer
    return None


def check_store_overwrite(serial: str, apk_path: Path, package_hint: str | None) -> dict | None:
    """Refusal fields (code store_app_present) when this build would replace a store-installed app, else None.

    A skipped check (package unreadable) is reported by the caller; here it returns {"code": "store_check_skipped"} with a warning only.
    """
    package = apk_package_name(apk_path) or package_hint
    if not package:
        return {"code": "store_check_skipped",
                "message": "package id of the APK could not be read (no aapt2 in the SDK build-tools) — pass --pkg <package> to check it"}
    installer = installer_of_package(serial, package)
    if installer not in STORE_INSTALLER_PACKAGES:
        return None
    return {"code": "store_app_present", "package": package, "installer": installer,
            "message": f"{package} is installed from a store ({installer}) on {serial}; this build has the same package id and would replace it",
            "next": "Build with a package id of its own (flavor or applicationIdSuffix, e.g. com.example.app.dev) and install that. "
                    "Only if the user explicitly wants the store app replaced, add --yes"}


def _build_tools_tool(name: str) -> str | None:
    """Newest SDK build-tools binary (aapt2, aapt); on PATH first"""
    found = sdk_tool(name)
    if found:
        return found
    roots = [Path.home() / "Library" / "Android" / "sdk", Path.home() / "Android" / "Sdk"]
    roots += [Path(value) for value in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")) if value]
    exe = f"{name}.exe" if os.name == "nt" else name
    for root in roots:
        versions = sorted((folder for folder in (root / "build-tools").glob("*") if (folder / exe).exists()),
                          key=lambda folder: _version_key(folder.name), reverse=True)
        if versions:
            return str(versions[0] / exe)
    return None


def _version_key(text: str) -> tuple:
    return tuple(int(part) if part.isdigit() else 0 for part in re.split(r"[.\-]", text))
