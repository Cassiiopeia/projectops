"""Never overwrite an app a store installed on an Android phone: read the APK's package id and the installer of that package on the device.

Fail closed: an APK whose package cannot be read, an adb answer that fails or looks odd, and any installer that is not a known sideload path
all stop the install (--yes only when the user says so). A build with a package id of its own (flavor, applicationIdSuffix) sits beside the store app.
"""
from __future__ import annotations

import re
from pathlib import Path

from pro_launch.runtime.android_device import adb
from pro_launch.runtime.apk_manifest import read_package_name

# Installers that mean "installed by hand": adb · pm · the system package installer. Anything else (Play, Galaxy Store, ONE store, an OEM store,
# a browser, a messenger) installed the app for its owner and counts as a store
SIDELOAD_INSTALLERS = ("", "null", "com.android.shell", "com.android.packageinstaller", "com.google.android.packageinstaller",
                       "com.samsung.android.packageinstaller")
INSTALLER_QUERY_TIMEOUT_SECONDS = 20
_PACKAGE_LINE_PATTERN = re.compile(r"^package:(\S+)\s+installer=(\S+)\s*$")


def installer_of_package(serial: str, package: str) -> tuple[bool, str | None]:
    """(answered, installer). answered False when adb failed or printed something that is not a package list; installer None when not installed"""
    result = adb(serial, "shell", "pm", "list", "packages", "-i", package, timeout=INSTALLER_QUERY_TIMEOUT_SECONDS)
    if not result.is_ok:
        return False, None
    installer = None
    for line in (line.strip() for line in result.text.splitlines()):
        if not line:
            continue
        found = _PACKAGE_LINE_PATTERN.match(line)
        if not found:
            return False, None   # not a package line, or one without an installer field: the owner cannot be told
        if found.group(1) == package:
            installer = found.group(2)
    return True, installer


def check_store_overwrite(serial: str, apk_path: Path) -> dict | None:
    """Refusal fields when this build may replace an app the owner got from a store, or when that cannot be told; None when it is safe.

    store_check_failed: the APK's package or the installer could not be read (fail closed)
    store_app_present: the same package id is installed by something that is not a sideload path
    """
    package = read_package_name(apk_path)
    if not package:
        return {"code": "store_check_failed",
                "message": f"the package id of {Path(apk_path).name} could not be read, so it cannot be checked against apps installed from a store",
                "next": "build the APK again (flutter build apk / gradle assemble) and check that it is a normal .apk; only if the user "
                        "accepts the risk, add --yes"}
    is_answered, installer = installer_of_package(serial, package)
    if not is_answered:
        return {"code": "store_check_failed", "package": package,
                "message": f"the installer of {package} on {serial} could not be read, so the store check could not run",
                "next": "check the device with device list (adb must answer), then run the command again; only if the user accepts "
                        "the risk, add --yes"}
    if installer is None or installer in SIDELOAD_INSTALLERS:
        return None
    return {"code": "store_app_present", "package": package, "installer": installer,
            "message": f"{package} is installed by {installer} on {serial}; this build has the same package id and would replace it",
            "next": "Build with a package id of its own (flavor or applicationIdSuffix, e.g. com.example.app.dev) and install that. "
                    "Only if the user explicitly wants the existing app replaced, add --yes"}
