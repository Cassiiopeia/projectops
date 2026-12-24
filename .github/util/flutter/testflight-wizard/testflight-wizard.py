#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ===================================================================
# Flutter iOS TestFlight initialization script
# ===================================================================
#
# This script automatically configures the build environment
# for iOS TestFlight deploys in a Flutter project.
#
# ★ Wizard-first architecture ★
# - This wizard generates every config file
# - GitHub Actions workflows use the generated files as is
# - No edits needed after the initial setup (one-time setup)
#
# Build pipeline:
#   1. flutter build ios --no-codesign (Flutter build)
#   2. xcodebuild archive (create the Xcode archive)
#   3. xcodebuild -exportArchive (create the IPA)
#   4. fastlane upload_testflight (TestFlight upload)
#
# Usage:
#   python3 testflight-wizard.py setup PROJECT_PATH BUNDLE_ID TEAM_ID PROFILE_NAME [USES_ENCRYPTION]
#   python3 testflight-wizard.py export-certificate [--identity SHA1] [--output PATH]
#
# Examples:
#   python3 testflight-wizard.py setup /path/to/project com.example.myapp ABC1234DEF "MyApp Distribution"
#   python3 testflight-wizard.py setup /path/to/project com.example.myapp ABC1234DEF "MyApp Distribution" false
#
# Files created/modified:
#   - ios/Gemfile                    (Fastlane dependencies)
#   - ios/fastlane/Fastfile          (TestFlight upload settings) ★ core
#   - ios/ExportOptions.plist        (IPA export settings) ★ core
#   - ios/Runner.xcodeproj           (Manual Signing on Runner Release/Profile only) ★ core
#   - ios/Runner/Info.plist          (encryption setting)
#
# export-certificate writes one .p12 and its password file (mode 600) for an existing
# Apple Distribution identity; it never creates or revokes certificates.
#
# Note: a 1:1 Python port of the old bash script (logic/text/exit codes preserved).
#       sed-based substitutions became string/regex substitutions, and patterns that sed
#       ran line by line ([^"]* etc.) were kept equivalent as newline-free patterns.
# ===================================================================

import argparse
import ctypes
import hashlib
import os
import plistlib
import re
import secrets
import shutil
import subprocess
import sys
from xml.parsers.expat import ExpatError

# Force UTF-8 so Korean/emoji output does not break on cp949 consoles, etc.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

# Color definitions (same palette as the old sh)
RED = "\033[0;31m"
GREEN = "\033[0;32m"
YELLOW = "\033[1;33m"
BLUE = "\033[0;34m"
CYAN = "\033[0;36m"
NC = "\033[0m"  # No Color


def _enable_ansi():
    """Try enabling ANSI on the Windows console. Prints without color on failure."""
    global RED, GREEN, YELLOW, BLUE, CYAN, NC
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        ok = False
        for std_handle in (-11, -12):  # STD_OUTPUT_HANDLE, STD_ERROR_HANDLE
            handle = kernel32.GetStdHandle(std_handle)
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                if kernel32.SetConsoleMode(handle, mode.value | 0x0004):
                    ok = True
        if not ok:
            raise OSError("SetConsoleMode failed")
    except Exception:
        RED = GREEN = YELLOW = BLUE = CYAN = NC = ""


_enable_ansi()

# Global settings (same role as the sh global variables)
PROJECT_PATH = ""
BUNDLE_ID = ""
TEAM_ID = ""
PROFILE_NAME = ""
USES_NON_EXEMPT_ENCRYPTION = "false"
TEMPLATE_DIR = ""

# File IO: surrogateescape + no newline conversion (newline="") to preserve bytes
_READ_KWARGS = _WRITE_KWARGS = dict(encoding="utf-8", errors="surrogateescape", newline="")

# >>> 공통 블록: 쓰기 게이트 (identical in testflight/playstore — compared by _shared/check-consistency.py)
# Every primitive that changes files (write, copy, move, delete, mkdir) goes through the gates below.
# With DRY_RUN the disk is untouched and only "what would happen" is printed.
#
# ⚠️ Why the overlay is needed
#   Some steps "write → read back to verify"; skipping only the write makes later steps read stale content,
#   take a different path than a real run and fail falsely. So in dry-run the content that
#   would have been written is kept in memory and read_text checks it first.
# Encoding/newline handling differs per wizard, so _READ_KWARGS/_WRITE_KWARGS outside the block are used.
DRY_RUN = False
NO_BACKUP = False
_DRY_FS = {}          # path -> content (virtual file content in dry-run)
_DRY_DELETED = set()  # paths treated as deleted in dry-run


def _dry(msg):
    print(f"{YELLOW}[dry-run]{NC} {msg}")


def copy_file(src, dst):
    """Replacement for shutil.copyfile — in dry-run, only prints the plan and updates the overlay."""
    if DRY_RUN:
        _dry(f"copy: {src} → {dst}")
        try:
            _DRY_FS[dst] = read_text(src)
            _DRY_DELETED.discard(dst)
        except OSError:
            pass
        return
    shutil.copyfile(src, dst)


def backup_file(path, suffix=".bak"):
    """Create a backup. Skipped with --no-backup."""
    if NO_BACKUP:
        return
    copy_file(path, f"{path}{suffix}")


def remove_file(path):
    """Delete — plan only in dry-run. Passes quietly if missing."""
    if DRY_RUN:
        _dry(f"delete: {path}")
        _DRY_FS.pop(path, None)
        _DRY_DELETED.add(path)
        return
    if os.path.exists(path):
        os.remove(path)


def move_file(src, dst):
    """Move (mainly backup restore) — plan only in dry-run."""
    if DRY_RUN:
        _dry(f"move: {src} → {dst}")
        try:
            _DRY_FS[dst] = read_text(src)
            _DRY_DELETED.discard(dst)
        except OSError:
            pass
        _DRY_FS.pop(src, None)
        _DRY_DELETED.add(src)
        return
    shutil.move(src, dst)


def make_dirs(path):
    if DRY_RUN:
        _dry(f"create directory: {path}")
        return
    os.makedirs(path, exist_ok=True)


def path_exists(path):
    """Existence check — honors the dry-run overlay."""
    if DRY_RUN:
        if path in _DRY_FS:
            return True
        if path in _DRY_DELETED:
            return False
    return os.path.exists(path)


def read_text(path):
    if DRY_RUN:
        if path in _DRY_FS:
            return _DRY_FS[path]
        if path in _DRY_DELETED:
            raise FileNotFoundError(path)
    with open(path, "r", **_READ_KWARGS) as f:
        return f.read()


def write_text(path, content):
    if DRY_RUN:
        _dry(f"write: {path} ({len(content)} bytes)")
        _DRY_FS[path] = content
        _DRY_DELETED.discard(path)
        return
    with open(path, "w", **_WRITE_KWARGS) as f:
        f.write(content)


def append_text(path, content):
    if DRY_RUN:
        _dry(f"append: {path}")
        base = read_text(path) if (path in _DRY_FS or path_exists(path)) else ""
        _DRY_FS[path] = base + content
        _DRY_DELETED.discard(path)
        return
    with open(path, "a", **_WRITE_KWARGS) as f:
        f.write(content)
# <<< 공통 블록: 쓰기 게이트


# Output functions
def print_step(msg):
    print(f"{CYAN}▶{NC} {msg}")


def print_info(msg):
    print(f"  {BLUE}→{NC} {msg}")


def print_success(msg):
    print(f"{GREEN}✓{NC} {msg}")


def print_warning(msg):
    print(f"{YELLOW}⚠{NC} {msg}")


def print_error(msg):
    print(f"{RED}✗{NC} {msg}")


# Help
def show_help():
    print(f"""{CYAN}Flutter iOS TestFlight setup script{NC}

{YELLOW}★ Wizard-first architecture ★{NC}
  This wizard generates every config file,
  and the GitHub Actions workflows use the generated files as they are.

{BLUE}Build pipeline:{NC}
  1. flutter build ios --no-codesign (Flutter build)
  2. xcodebuild archive (create the Xcode archive)
  3. xcodebuild -exportArchive (create the IPA)
  4. fastlane upload_testflight (upload to TestFlight)

{BLUE}Usage (recommended — named flags):{NC}
  python3 testflight-wizard.py setup \\
    --project-path /path/to/project \\
    --bundle-id com.example.myapp \\
    --team-id ABC1234DEF \\
    --profile-name "MyApp Distribution"

{BLUE}Usage (legacy — positional arguments, still supported):{NC}
  python3 testflight-wizard.py setup PROJECT_PATH BUNDLE_ID TEAM_ID PROFILE_NAME [USES_ENCRYPTION]

{BLUE}Parameters:{NC}
  --project-path      Flutter project root path
  --bundle-id         iOS app Bundle ID (e.g. com.example.myapp)
  --team-id           Apple Developer Team ID (10 characters)
  --profile-name      Provisioning Profile name
  --uses-encryption   Whether the app uses encryption (true/false, default: false)

{BLUE}Common options (same in all three wizards):{NC}
  --dry-run           Print what would change without touching any file
  --no-backup         Do not create backups (.bak) of existing files
  --non-interactive   Run without confirmation prompts (for CI)

{BLUE}Examples:{NC}
  python3 testflight-wizard.py setup --project-path . --bundle-id com.example.myapp \\
    --team-id ABC1234DEF --profile-name "MyApp Distribution" --dry-run
  python3 testflight-wizard.py setup /path/to/project com.example.myapp ABC1234DEF "MyApp Distribution"

{BLUE}Files created or modified:{NC}
  - ios/Gemfile                    Fastlane dependencies
  - ios/fastlane/Fastfile          TestFlight upload setup ★
  - ios/ExportOptions.plist        IPA export settings ★
  - ios/Runner.xcodeproj           Manual Signing on Runner Release/Profile ★ (Debug untouched)
  - ios/Runner/Info.plist          Encryption setting (ITSAppUsesNonExemptEncryption)

{BLUE}Reuse an existing distribution certificate:{NC}
  python3 testflight-wizard.py export-certificate [--identity SHA1] [--output PATH] [--keychain PATH]
  Lists valid Apple Distribution identities, exports only the one you pick to a .p12
  with a random password (both files mode 600). Nothing is created or revoked.
""")


# Validate parameters
def validate_params(params):
    global PROJECT_PATH, BUNDLE_ID, TEAM_ID, PROFILE_NAME, USES_NON_EXEMPT_ENCRYPTION

    if len(params) < 4:
        print_error("Not enough parameters.")
        print("")
        show_help()
        sys.exit(1)

    PROJECT_PATH = params[0]
    BUNDLE_ID = params[1]
    TEAM_ID = params[2]
    PROFILE_NAME = params[3]
    # 5th parameter: whether encryption is used (default: false)
    USES_NON_EXEMPT_ENCRYPTION = params[4] if len(params) >= 5 and params[4] else "false"

    # Check the project path
    if not os.path.isdir(PROJECT_PATH):
        print_error(f"Project path does not exist: {PROJECT_PATH}")
        sys.exit(1)

    # Check pubspec.yaml (Flutter project)
    if not path_exists(f"{PROJECT_PATH}/pubspec.yaml"):
        print_error("Not a Flutter project (no pubspec.yaml)")
        sys.exit(1)

    # Check the ios folder
    if not os.path.isdir(f"{PROJECT_PATH}/ios"):
        print_error("No ios folder. Run 'flutter create .' first.")
        sys.exit(1)

    # Check the Bundle ID format
    if "." not in BUNDLE_ID:
        print_error(f"Invalid Bundle ID format: {BUNDLE_ID}")
        print_error("Example: com.example.myapp")
        sys.exit(1)

    # Check the Team ID length
    if len(TEAM_ID) != 10:
        print_error(f"Team ID must be 10 characters: {TEAM_ID}")
        sys.exit(1)

    # Validate the encryption setting (only true/false allowed)
    if USES_NON_EXEMPT_ENCRYPTION not in ("true", "false"):
        print_warning(f"Invalid encryption value: {USES_NON_EXEMPT_ENCRYPTION}")
        print_warning("Using the default 'false'.")
        USES_NON_EXEMPT_ENCRYPTION = "false"


# Find the template directory
def find_template_dir():
    global TEMPLATE_DIR
    # Relative to the script location
    script_dir = os.path.dirname(os.path.abspath(__file__))
    TEMPLATE_DIR = f"{script_dir}/templates"

    if not os.path.isdir(TEMPLATE_DIR):
        print_error(f"Template directory not found: {TEMPLATE_DIR}")
        sys.exit(1)

    print_info(f"Template directory: {TEMPLATE_DIR}")


# Create the Gemfile
def create_gemfile():
    print_step("Creating Gemfile...")

    gemfile_path = f"{PROJECT_PATH}/ios/Gemfile"

    # Back up the existing file
    if path_exists(gemfile_path):
        print_warning(f"Backing up existing Gemfile: {gemfile_path}.bak")
        backup_file(gemfile_path)

    # Single source: templates/Gemfile (fastlane floor and comments live there)
    with open(f"{TEMPLATE_DIR}/Gemfile", encoding="utf-8") as template_gemfile:
        write_text(gemfile_path, template_gemfile.read())

    print_success(f"Gemfile created: {gemfile_path}")


# Create the Fastfile (copied from the template)
# ★ This file is used directly by the GitHub Actions workflow ★
def create_fastfile():
    print_step("Creating Fastfile...")

    fastlane_dir = f"{PROJECT_PATH}/ios/fastlane"
    fastfile_path = f"{fastlane_dir}/Fastfile"
    template_fastfile = f"{TEMPLATE_DIR}/Fastfile.ios.template"

    # Create the fastlane directory
    make_dirs(fastlane_dir)

    # Back up the existing file
    if path_exists(fastfile_path):
        print_warning(f"Backing up existing Fastfile: {fastfile_path}.bak")
        backup_file(fastfile_path)

    # Check the template file exists
    if not path_exists(template_fastfile):
        print_error(f"Fastfile template not found: {template_fastfile}")
        sys.exit(1)

    # Copy from the template
    copy_file(template_fastfile, fastfile_path)

    print_success(f"Fastfile created: {fastfile_path}")
    print_info("  → The GitHub Actions workflow uses this file directly")


# Create ExportOptions.plist (needed for xcodebuild -exportArchive)
def create_export_options_plist():
    print_step("Creating ExportOptions.plist...")

    export_options_path = f"{PROJECT_PATH}/ios/ExportOptions.plist"
    template_export_options = f"{TEMPLATE_DIR}/ExportOptions.plist"

    # Back up the existing file
    if path_exists(export_options_path):
        print_warning(f"Backing up existing ExportOptions.plist: {export_options_path}.bak")
        backup_file(export_options_path)

    # Check the template file exists
    if path_exists(template_export_options):
        # Copy from the template and substitute placeholders
        content = read_text(template_export_options)
        content = content.replace("{{TEAM_ID}}", TEAM_ID)
        content = content.replace("{{BUNDLE_ID}}", BUNDLE_ID)
        content = content.replace("{{PROFILE_NAME}}", PROFILE_NAME)
        write_text(export_options_path, content)
        print_info("  → Created from the template")
    else:
        # No template: create it directly
        write_text(export_options_path, f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>method</key>
    <string>app-store</string>
    <key>teamID</key>
    <string>{TEAM_ID}</string>
    <key>provisioningProfiles</key>
    <dict>
        <key>{BUNDLE_ID}</key>
        <string>{PROFILE_NAME}</string>
    </dict>
    <key>signingStyle</key>
    <string>manual</string>
    <key>signingCertificate</key>
    <string>Apple Distribution</string>
    <key>manageAppVersionAndBuildNumber</key>
    <false/>
    <key>stripSwiftSymbols</key>
    <true/>
    <key>uploadBitcode</key>
    <false/>
    <key>uploadSymbols</key>
    <true/>
</dict>
</plist>
""")

    print_success(f"ExportOptions.plist created: {export_options_path}")
    print_info(f"  • Team ID: {TEAM_ID}")
    print_info(f"  • Bundle ID: {BUNDLE_ID}")
    print_info(f"  • Profile Name: {PROFILE_NAME}")


def _newline_of(content):
    """The file's own line ending, so that added lines do not mix LF into a CRLF file"""
    return "\r\n" if "\r\n" in content else "\n"


# Update .gitignore (optional)
def update_gitignore():
    print_step("Checking .gitignore...")

    gitignore_path = f"{PROJECT_PATH}/ios/.gitignore"

    # Gemfile.lock is usually not committed
    if path_exists(gitignore_path):
        content = read_text(gitignore_path)
        if not re.search("Gemfile.lock", content):
            # Through the gate — in dry-run nothing is actually added
            newline = _newline_of(content)
            append_text(gitignore_path, newline.join(["", "# Fastlane", "Gemfile.lock", ""]))
            print_info("Added Gemfile.lock to .gitignore")

    print_success(".gitignore checked")


# Add the encryption setting to Info.plist (Export Compliance)
def nested_key_paths(value, key, path=()):
    """Where a key sits below the root dictionary of a parsed plist, as "Outer > Inner" paths"""
    children = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else []
    found = []
    for name, child in children:
        if name == key and path:
            found.append(" > ".join(path))
        found += nested_key_paths(child, key, path + (str(name),))
    return found


def update_info_plist_encryption():
    print_step("Adding the encryption setting to Info.plist...")

    info_plist_path = f"{PROJECT_PATH}/ios/Runner/Info.plist"

    if not path_exists(info_plist_path):
        print_error(f"Info.plist not found: {info_plist_path}")
        return 1

    content = read_text(info_plist_path)
    encryption_value = "true" if USES_NON_EXEMPT_ENCRYPTION == "true" else "false"
    try:
        root = plistlib.loads(content.encode("utf-8"))
    except (ExpatError, plistlib.InvalidFileException, ValueError) as error:
        print_error(f"Info.plist is not a readable plist: {error}")
        return 1

    stray_paths = nested_key_paths(root, "ITSAppUsesNonExemptEncryption")
    if stray_paths:
        print_warning(f"ITSAppUsesNonExemptEncryption is also inside: {', '.join(stray_paths)}. "
                      "Apple reads only the root value: delete those copies by hand")

    # Only the root dictionary counts: the key inside a nested dictionary is not read by Apple
    if "ITSAppUsesNonExemptEncryption" in root:
        updated = re.sub(
            r"(<key>ITSAppUsesNonExemptEncryption</key>\s*)<(?:true|false)\s*/>",
            rf"\g<1><{encryption_value}/>",
            content,
        )
        done_message = "ITSAppUsesNonExemptEncryption value updated"
    else:
        # The last </dict> closes the root dictionary
        head, closing_tag, tail = content.rpartition("</dict>")
        newline = _newline_of(content)
        updated = (f"{head}\t<key>ITSAppUsesNonExemptEncryption</key>{newline}\t<{encryption_value}/>{newline}"
                   f"{closing_tag}{tail}")
        done_message = f"ITSAppUsesNonExemptEncryption added: <{encryption_value}/>"

    backup_file(info_plist_path)
    print_info(f"Backup created: {info_plist_path}.bak")
    write_text(info_plist_path, updated)

    # Verify the root value itself, not only that the text is present
    try:
        saved = plistlib.loads(read_text(info_plist_path).encode("utf-8")).get("ITSAppUsesNonExemptEncryption")
    except (ExpatError, plistlib.InvalidFileException, ValueError):
        saved = None
    if saved is not (encryption_value == "true"):
        print_error("Failed to set ITSAppUsesNonExemptEncryption!")
        move_file(f"{info_plist_path}.bak", info_plist_path)
        return 1
    print_success(done_message)
    remove_file(f"{info_plist_path}.bak")
    return 0


# Change the Bundle ID in the Xcode project (to match the Apple Developer settings)
def update_bundle_id():
    print_step("Checking and updating the Bundle ID...")

    pbxproj_path = f"{PROJECT_PATH}/ios/Runner.xcodeproj/project.pbxproj"

    if not path_exists(pbxproj_path):
        print_error(f"project.pbxproj not found: {pbxproj_path}")
        return 1

    content = read_text(pbxproj_path)

    # Skip if the entered Bundle ID already exists
    if f"PRODUCT_BUNDLE_IDENTIFIER = {BUNDLE_ID};" in content:
        print_info(f"Bundle ID is already set correctly: {BUNDLE_ID}")
        return 0

    # Extract the Runner app's Bundle ID from project.pbxproj (excluding RunnerTests)
    current_bundle_id = ""
    for line in content.splitlines():
        if "PRODUCT_BUNDLE_IDENTIFIER = " in line and "RunnerTests" not in line:
            value = re.sub(r".*= ", "", line)          # sed 's/.*= //'
            value = re.sub(r";$", "", value)           # sed 's/;$//'
            current_bundle_id = re.sub(r"\s", "", value)  # tr -d '[:space:]'
            break

    if not current_bundle_id:
        print_error("Could not find the current Bundle ID")
        return 1

    print_info(f"Current Bundle ID: {current_bundle_id}")
    print_info(f"New Bundle ID: {BUNDLE_ID}")

    # Change it if the Bundle ID differs
    if current_bundle_id != BUNDLE_ID:
        print_warning("The Bundle ID differs. Changing it automatically...")

        # Create a backup
        backup_file(pbxproj_path, ".bundleid.bak")

        # Change the Runner app's Bundle ID (exact match)
        content = content.replace(
            f"PRODUCT_BUNDLE_IDENTIFIER = {current_bundle_id};",
            f"PRODUCT_BUNDLE_IDENTIFIER = {BUNDLE_ID};",
        )

        # Also change the RunnerTests Bundle ID (Runner app Bundle ID + .RunnerTests)
        content = content.replace(
            f"PRODUCT_BUNDLE_IDENTIFIER = {current_bundle_id}.RunnerTests;",
            f"PRODUCT_BUNDLE_IDENTIFIER = {BUNDLE_ID}.RunnerTests;",
        )
        write_text(pbxproj_path, content)

        # Verify the change
        if f"PRODUCT_BUNDLE_IDENTIFIER = {BUNDLE_ID};" in read_text(pbxproj_path):
            print_success(f"Bundle ID changed: {current_bundle_id} → {BUNDLE_ID}")
            remove_file(f"{pbxproj_path}.bundleid.bak")
        else:
            print_error("Failed to change the Bundle ID!")
            move_file(f"{pbxproj_path}.bundleid.bak", pbxproj_path)
            return 1

    return 0


# ===================================================================
# project.pbxproj signing patch
# ===================================================================
# Only the Runner target's distribution configurations get manual signing.
# Debug and the project-level configurations stay as they are, so on-device
# debug runs keep automatic signing with the development identity.

# Configurations of the Runner target that CI archives or profiles
SIGNED_CONFIGURATION_NAMES = ("Release", "Profile")
RUNNER_TARGET_NAME = "Runner"
DISTRIBUTION_IDENTITY = "Apple Distribution"

# pbxproj object header: <24 hex id> /* comment */ = {
_PBX_OBJECT_HEADER = re.compile(r"^[ \t]*([0-9A-Fa-f]{24})(?: /\*.*?\*/)? = \{", re.M)
# Bare pbxproj values; anything else is written quoted
_PBX_BARE_VALUE = re.compile(r"^[A-Za-z0-9_$/:.\-]+$")
_PBX_BARE_KEY = re.compile(r"^[A-Za-z0-9_]+$")


def _distribution_signing_settings():
    """Build settings for Release/Profile: (key, value) in pbxproj key order"""
    return [
        ("CODE_SIGN_IDENTITY", DISTRIBUTION_IDENTITY),
        ("CODE_SIGN_IDENTITY[sdk=iphoneos*]", DISTRIBUTION_IDENTITY),
        ("CODE_SIGN_STYLE", "Manual"),
        ("DEVELOPMENT_TEAM", TEAM_ID),
        ("PROVISIONING_PROFILE_SPECIFIER", PROFILE_NAME),
    ]


def _find_matching_brace(content, open_index):
    """Index of the } closing content[open_index] (skips strings and /* */ comments), -1 if none"""
    depth = 0
    index = open_index
    length = len(content)
    while index < length:
        char = content[index]
        if char == '"':
            index += 1
            while index < length and content[index] != '"':
                index += 2 if content[index] == "\\" else 1
        elif content.startswith("/*", index):
            end = content.find("*/", index + 2)
            if end < 0:
                return -1
            index = end + 1
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return -1


def _find_pbx_object(content, object_id):
    """(open brace index, close brace index) of the object with this id, or None"""
    for match in _PBX_OBJECT_HEADER.finditer(content):
        if match.group(1) == object_id:
            open_index = match.end() - 1
            close_index = _find_matching_brace(content, open_index)
            return (open_index, close_index) if close_index > 0 else None
    return None


def _find_build_settings_span(content, open_index, close_index):
    """(open, close) brace indexes of buildSettings inside one object, or None"""
    match = re.compile(r"\bbuildSettings = \{").search(content, open_index, close_index)
    if not match:
        return None
    settings_open = match.end() - 1
    settings_close = _find_matching_brace(content, settings_open)
    return (settings_open, settings_close) if settings_close > 0 else None


def _object_attribute(block, key):
    """Top-level scalar attribute of an object block (buildSettings content excluded)"""
    settings_match = re.search(r"\bbuildSettings = \{", block)
    if settings_match:
        settings_close = _find_matching_brace(block, settings_match.end() - 1)
        block = block[:settings_match.start()] + block[settings_close + 1:]
    match = re.search(r"(?:^|[{;\s])" + re.escape(key) + r" = ([^;\n]*);", block)
    return _unquote_pbx_value(match.group(1)) if match else None


def _unquote_pbx_value(raw_value):
    value = raw_value.strip()
    if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
        return re.sub(r"\\(.)", r"\1", value[1:-1])
    return value


def _quote_pbx_value(value):
    if _PBX_BARE_VALUE.match(value):
        return value
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _format_pbx_key(key):
    return key if _PBX_BARE_KEY.match(key) else f'"{key}"'


def _find_runner_configurations(content):
    """Runner target configurations: [(name, object id)] in list order, or None if not found"""
    configuration_list_id = None
    for match in _PBX_OBJECT_HEADER.finditer(content):
        open_index = match.end() - 1
        close_index = _find_matching_brace(content, open_index)
        block = content[open_index:close_index + 1]
        if (_object_attribute(block, "isa") == "PBXNativeTarget"
                and _object_attribute(block, "name") == RUNNER_TARGET_NAME):
            configuration_list_id = _object_attribute(block, "buildConfigurationList")
            break
    if not configuration_list_id:
        return None

    configuration_list_id = configuration_list_id.split()[0]
    span = _find_pbx_object(content, configuration_list_id)
    if not span:
        return None
    list_block = content[span[0]:span[1] + 1]
    ids_match = re.search(r"buildConfigurations = \((.*?)\);", list_block, re.S)
    if not ids_match:
        return None

    configurations = []
    for configuration_id in re.findall(r"\b([0-9A-Fa-f]{24})\b", ids_match.group(1)):
        configuration_span = _find_pbx_object(content, configuration_id)
        if not configuration_span:
            continue
        block = content[configuration_span[0]:configuration_span[1] + 1]
        configurations.append((_object_attribute(block, "name") or "?", configuration_id))
    return configurations


def _set_build_setting(settings_body, key, value):
    """Set one key inside a buildSettings body > (new body, old value or None if added)"""
    formatted_line_value = f"{_format_pbx_key(key)} = {_quote_pbx_value(value)};"
    key_pattern = re.compile(r"^([ \t]*)\"?" + re.escape(key) + r"\"? = (.*);[ \t]*(?=\r?$)", re.M)
    existing = key_pattern.search(settings_body)
    if existing:
        old_value = _unquote_pbx_value(existing.group(2))
        if old_value == value:
            return settings_body, old_value
        new_line = existing.group(1) + formatted_line_value
        return settings_body[:existing.start()] + new_line + settings_body[existing.end():], old_value

    # New key: inserted at its sorted position among the top-level keys (Xcode keeps them sorted)
    key_lines = list(re.finditer(r'^([ \t]+)(?:"([^"\n]+)"|([^\s=]+)) = ', settings_body, re.M))
    indent = min((m.group(1) for m in key_lines), key=len) if key_lines else "\t\t\t\t"
    top_level_lines = [m for m in key_lines if m.group(1) == indent]
    insert_at = None
    for line_match in top_level_lines:
        if (line_match.group(2) or line_match.group(3)) > key:
            insert_at = line_match.start()
            break
    if insert_at is None:
        insert_at = settings_body.rfind("\n") + 1
    new_line = f"{indent}{formatted_line_value}{_newline_of(settings_body)}"
    return settings_body[:insert_at] + new_line + settings_body[insert_at:], None


def _apply_signing_to_configuration(content, configuration_id, settings):
    """Apply settings to one XCBuildConfiguration > (new content, [(key, old, new)] changed)"""
    span = _find_pbx_object(content, configuration_id)
    settings_span = _find_build_settings_span(content, span[0], span[1]) if span else None
    if not settings_span:
        return content, None
    body_start, body_end = settings_span[0] + 1, settings_span[1]
    settings_body = content[body_start:body_end]
    changes = []
    for key, value in settings:
        settings_body, old_value = _set_build_setting(settings_body, key, value)
        if old_value != value:
            changes.append((key, old_value, value))
    return content[:body_start] + settings_body + content[body_end:], changes


def _read_signing_settings(content, configuration_id, keys):
    """Current values of keys in one configuration's buildSettings: {key: value or None}"""
    span = _find_pbx_object(content, configuration_id)
    settings_span = _find_build_settings_span(content, span[0], span[1]) if span else None
    body = content[settings_span[0] + 1:settings_span[1]] if settings_span else ""
    values = {}
    for key in keys:
        match = re.search(r"^[ \t]*\"?" + re.escape(key) + r"\"? = (.*);[ \t]*(?=\r?$)", body, re.M)
        values[key] = _unquote_pbx_value(match.group(1)) if match else None
    return values


def _print_signing_summary(summary, untouched_names):
    """Per-configuration summary of changed build settings"""
    print("")
    print(f"{CYAN}Signing changes in the {RUNNER_TARGET_NAME} target:{NC}")
    for configuration_name, changes in summary:
        if not changes:
            print(f"  • {configuration_name}: already set, nothing changed")
            continue
        print(f"  • {configuration_name}:")
        for key, old_value, new_value in changes:
            before = "(not set)" if old_value is None else old_value
            print(f"      {key}: {before} → {new_value}")
    for configuration_name in untouched_names:
        print(f"  • {configuration_name}: unchanged")
    print("")


def _warn_manual_debug_signing(content, configurations):
    """Hint when Debug already uses manual distribution signing (left as is, but breaks device runs)"""
    for configuration_name, configuration_id in configurations:
        if configuration_name != "Debug":
            continue
        debug_settings = _read_signing_settings(content, configuration_id, ("CODE_SIGN_STYLE", "CODE_SIGN_IDENTITY"))
        if debug_settings["CODE_SIGN_STYLE"] == "Manual" or debug_settings["CODE_SIGN_IDENTITY"] == DISTRIBUTION_IDENTITY:
            print_warning("Debug already uses manual/distribution signing, so on-device debug runs may fail to sign.")
            print_info("  Xcode → Runner → Signing & Capabilities → Debug → turn on 'Automatically manage signing'")


def _restore_pbxproj_backup(pbxproj_path):
    if path_exists(f"{pbxproj_path}.bak"):
        move_file(f"{pbxproj_path}.bak", pbxproj_path)


# Manual signing on the Runner target's Release/Profile only (required for CI builds)
def patch_xcode_project():
    print_step("Setting manual distribution signing on Runner Release and Profile...")

    pbxproj_path = f"{PROJECT_PATH}/ios/Runner.xcodeproj/project.pbxproj"

    if not path_exists(pbxproj_path):
        print_error(f"project.pbxproj not found: {pbxproj_path}")
        return 1

    # Bundle ID first (stops the script on failure)
    rc = update_bundle_id()
    if rc != 0:
        sys.exit(rc)

    backup_file(pbxproj_path)
    content = read_text(pbxproj_path)

    # Locate the Runner target's configurations by name
    configurations = _find_runner_configurations(content)
    if not configurations:
        print_error(f"Could not find the {RUNNER_TARGET_NAME} target's build configurations in project.pbxproj")
        print_warning("To set it manually:")
        print_info("  Open Xcode → Runner target → Signing & Capabilities → Release/Profile → Manual, choose the Team and profile")
        _restore_pbxproj_backup(pbxproj_path)
        return 1

    signed = [(name, cid) for name, cid in configurations if name in SIGNED_CONFIGURATION_NAMES]
    untouched_names = [name for name, _ in configurations if name not in SIGNED_CONFIGURATION_NAMES]
    if not any(name == "Release" for name, _ in signed):
        print_error(f"The {RUNNER_TARGET_NAME} target has no Release configuration (found: {', '.join(n for n, _ in configurations)})")
        _restore_pbxproj_backup(pbxproj_path)
        return 1

    # Edit each signed configuration's buildSettings
    settings = _distribution_signing_settings()
    summary = []
    for configuration_name, configuration_id in signed:
        content, changes = _apply_signing_to_configuration(content, configuration_id, settings)
        if changes is None:
            print_error(f"{configuration_name} has no buildSettings block")
            _restore_pbxproj_backup(pbxproj_path)
            return 1
        summary.append((configuration_name, changes))

    write_text(pbxproj_path, content)

    # Read back and verify every signed configuration
    written = read_text(pbxproj_path)
    expected = dict(settings)
    for configuration_name, configuration_id in signed:
        actual = _read_signing_settings(written, configuration_id, expected.keys())
        mismatched = [key for key, value in expected.items() if actual.get(key) != value]
        if mismatched:
            print_error(f"Verification failed for {configuration_name}: {', '.join(mismatched)}")
            print_info(f"  • project.pbxproj path: {pbxproj_path}")
            _restore_pbxproj_backup(pbxproj_path)
            return 1

    remove_file(f"{pbxproj_path}.bak")
    _print_signing_summary(summary, untouched_names)
    _warn_manual_debug_signing(written, configurations)
    if any(name != "Debug" for name in untouched_names):
        print_warning("Configurations other than Debug, Release and Profile (for example flavors) were left as they are.")
    print_success("Xcode project configured (manual signing on Release and Profile only)")
    return 0


# ===================================================================
# Reuse an existing distribution certificate (export-certificate)
# ===================================================================
# Exports exactly one Apple Distribution identity (certificate + private key) to a .p12.
# `security export -t identities` would export every identity in the keychain, so the
# chosen identity is exported through the Security framework (SecItemExport) instead.
# This path never creates or revokes certificates on the Apple Developer portal.

DISTRIBUTION_IDENTITY_PREFIXES = ("Apple Distribution:", "iPhone Distribution:")
DEFAULT_CERTIFICATE_OUTPUT = os.path.join("~", "Downloads", "apple_distribution.p12")
CERTIFICATE_PASSWORD_SUFFIX = ".password.txt"
# Random .p12 password length in bytes before URL-safe base64 (32 characters)
CERTIFICATE_PASSWORD_BYTES = 24
SECRET_FILE_MODE = 0o600
# security find-identity row: "  1) <40 hex SHA-1> "Apple Distribution: Name (TEAMID)""
_FIND_IDENTITY_ROW = re.compile(r'^\s*\d+\)\s+([0-9A-Fa-f]{40})\s+"(.+?)"')

# Security framework constants
_SEC_FORMAT_PKCS12 = 12              # SecExternalFormat kSecFormatPKCS12
_SEC_KEY_PARAMS_VERSION = 0          # SEC_KEY_IMPORT_EXPORT_PARAMS_VERSION
_CF_STRING_ENCODING_UTF8 = 0x08000100
_ERR_SEC_ITEM_NOT_FOUND = -25300


def list_valid_distribution_identities(keychain_path=None):
    """security find-identity -p codesigning -v > [(sha1, name)] for distribution identities only"""
    command = ["security", "find-identity", "-p", "codesigning", "-v"]
    if keychain_path:
        # security resolves bare names against ~/Library/Keychains, so pass an absolute path
        command.append(os.path.abspath(os.path.expanduser(keychain_path)))
    completed = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace")
    if completed.returncode != 0:
        raise RuntimeError((completed.stderr or completed.stdout).strip() or "security find-identity failed")
    identities, seen_sha1 = [], set()
    for line in (completed.stdout or "").splitlines():
        match = _FIND_IDENTITY_ROW.match(line)
        if not match:
            continue
        sha1, name = match.group(1).upper(), match.group(2)
        if name.startswith(DISTRIBUTION_IDENTITY_PREFIXES) and sha1 not in seen_sha1:
            seen_sha1.add(sha1)
            identities.append((sha1, name))
    return identities


def describe_certificate(certificate_der):
    """Certificate DER > (serial, expiry) via openssl, '?' when unreadable"""
    completed = subprocess.run(
        ["openssl", "x509", "-inform", "DER", "-noout", "-serial", "-enddate"],
        input=certificate_der, capture_output=True,
    )
    serial, expiry = "?", "?"
    for line in completed.stdout.decode("utf-8", "replace").splitlines():
        if line.startswith("serial="):
            serial = line.split("=", 1)[1].strip()
        elif line.startswith("notAfter="):
            expiry = line.split("=", 1)[1].strip()
    return serial, expiry


class _KeyExportParameters(ctypes.Structure):
    # SecItemImportExportKeyParameters
    _fields_ = [
        ("version", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("passphrase", ctypes.c_void_p),
        ("alertTitle", ctypes.c_void_p),
        ("alertPrompt", ctypes.c_void_p),
        ("accessRef", ctypes.c_void_p),
        ("keyUsage", ctypes.c_void_p),
        ("keyAttributes", ctypes.c_void_p),
    ]


class _KeychainIdentities:
    """Keychain identities through the Security framework: SHA-1 lookup, single-identity PKCS#12 export"""

    def __init__(self, keychain_path=None):
        void_p = ctypes.c_void_p
        self.core = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        self.security = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
        core, security = self.core, self.security

        core.CFStringCreateWithCString.restype = void_p
        core.CFStringCreateWithCString.argtypes = [void_p, ctypes.c_char_p, ctypes.c_uint32]
        core.CFDictionaryCreate.restype = void_p
        core.CFDictionaryCreate.argtypes = [void_p, ctypes.POINTER(void_p), ctypes.POINTER(void_p), ctypes.c_long, void_p, void_p]
        core.CFArrayCreate.restype = void_p
        core.CFArrayCreate.argtypes = [void_p, ctypes.POINTER(void_p), ctypes.c_long, void_p]
        core.CFArrayGetCount.restype = ctypes.c_long
        core.CFArrayGetCount.argtypes = [void_p]
        core.CFArrayGetValueAtIndex.restype = void_p
        core.CFArrayGetValueAtIndex.argtypes = [void_p, ctypes.c_long]
        core.CFDataGetLength.restype = ctypes.c_long
        core.CFDataGetLength.argtypes = [void_p]
        core.CFDataGetBytePtr.restype = void_p
        core.CFDataGetBytePtr.argtypes = [void_p]
        core.CFRelease.restype = None
        core.CFRelease.argtypes = [void_p]
        security.SecItemCopyMatching.restype = ctypes.c_int32
        security.SecItemCopyMatching.argtypes = [void_p, ctypes.POINTER(void_p)]
        security.SecIdentityCopyCertificate.restype = ctypes.c_int32
        security.SecIdentityCopyCertificate.argtypes = [void_p, ctypes.POINTER(void_p)]
        security.SecCertificateCopyData.restype = void_p
        security.SecCertificateCopyData.argtypes = [void_p]
        security.SecKeychainOpen.restype = ctypes.c_int32
        security.SecKeychainOpen.argtypes = [ctypes.c_char_p, ctypes.POINTER(void_p)]
        security.SecItemExport.restype = ctypes.c_int32
        security.SecItemExport.argtypes = [void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(_KeyExportParameters), ctypes.POINTER(void_p)]

        self._owned = []          # CF objects released in close()
        self.identity_by_sha1 = {}  # SHA-1 (upper hex) -> (SecIdentityRef, certificate DER)
        self._load_identities(keychain_path)

    def _symbol(self, library, name):
        return ctypes.c_void_p.in_dll(library, name).value

    def _cf_string(self, text):
        ref = self.core.CFStringCreateWithCString(None, text.encode("utf-8"), _CF_STRING_ENCODING_UTF8)
        self._owned.append(ref)
        return ref

    def _cf_data_bytes(self, data_ref):
        return ctypes.string_at(self.core.CFDataGetBytePtr(data_ref), self.core.CFDataGetLength(data_ref))

    def _load_identities(self, keychain_path):
        core, security = self.core, self.security
        keys = [self._symbol(security, "kSecClass"), self._symbol(security, "kSecMatchLimit"), self._symbol(security, "kSecReturnRef")]
        values = [self._symbol(security, "kSecClassIdentity"), self._symbol(security, "kSecMatchLimitAll"), self._symbol(core, "kCFBooleanTrue")]

        # Optional keychain file instead of the default search list
        if keychain_path:
            keychain_ref = ctypes.c_void_p()
            absolute_path = os.path.abspath(os.path.expanduser(keychain_path))
            status = security.SecKeychainOpen(absolute_path.encode("utf-8"), ctypes.byref(keychain_ref))
            if status != 0:
                raise RuntimeError(f"SecKeychainOpen failed ({status})")
            self._owned.append(keychain_ref.value)
            keychain_values = (ctypes.c_void_p * 1)(keychain_ref.value)
            array_callbacks = ctypes.addressof(ctypes.c_char.in_dll(core, "kCFTypeArrayCallBacks"))
            search_list = core.CFArrayCreate(None, keychain_values, 1, array_callbacks)
            self._owned.append(search_list)
            keys.append(self._symbol(security, "kSecMatchSearchList"))
            values.append(search_list)

        key_array = (ctypes.c_void_p * len(keys))(*keys)
        value_array = (ctypes.c_void_p * len(values))(*values)
        query = core.CFDictionaryCreate(
            None, key_array, value_array, len(keys),
            ctypes.addressof(ctypes.c_char.in_dll(core, "kCFTypeDictionaryKeyCallBacks")),
            ctypes.addressof(ctypes.c_char.in_dll(core, "kCFTypeDictionaryValueCallBacks")),
        )
        self._owned.append(query)

        result = ctypes.c_void_p()
        status = security.SecItemCopyMatching(query, ctypes.byref(result))
        if status == _ERR_SEC_ITEM_NOT_FOUND:
            return
        if status != 0:
            raise RuntimeError(f"SecItemCopyMatching failed ({status})")
        self._owned.append(result.value)

        # Index identities by the SHA-1 of their certificate (same value find-identity prints)
        for index in range(core.CFArrayGetCount(result.value)):
            identity_ref = core.CFArrayGetValueAtIndex(result.value, index)
            certificate_ref = ctypes.c_void_p()
            if security.SecIdentityCopyCertificate(identity_ref, ctypes.byref(certificate_ref)) != 0:
                continue
            self._owned.append(certificate_ref.value)
            data_ref = security.SecCertificateCopyData(certificate_ref.value)
            if not data_ref:
                continue
            certificate_der = self._cf_data_bytes(data_ref)
            core.CFRelease(data_ref)
            sha1 = hashlib.sha1(certificate_der).hexdigest().upper()
            self.identity_by_sha1.setdefault(sha1, (identity_ref, certificate_der))

    def export_pkcs12(self, sha1, password):
        """One identity (certificate + private key) > PKCS#12 bytes protected by password"""
        identity_ref, _ = self.identity_by_sha1[sha1]
        parameters = _KeyExportParameters()
        parameters.version = _SEC_KEY_PARAMS_VERSION
        parameters.passphrase = self._cf_string(password)
        exported = ctypes.c_void_p()
        status = self.security.SecItemExport(identity_ref, _SEC_FORMAT_PKCS12, 0, ctypes.byref(parameters), ctypes.byref(exported))
        if status != 0 or not exported.value:
            raise RuntimeError(f"SecItemExport failed ({status}); the keychain may have refused the private key export")
        try:
            return self._cf_data_bytes(exported.value)
        finally:
            self.core.CFRelease(exported.value)

    def close(self):
        for ref in reversed(self._owned):
            if ref:
                self.core.CFRelease(ref)
        self._owned = []


def _write_secret_file(path, data):
    """New file with mode 600 (refuses to overwrite) — plan only in dry-run"""
    if DRY_RUN:
        _dry(f"write: {path} ({len(data)} bytes, mode 600)")
        return
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, SECRET_FILE_MODE)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)
    os.chmod(path, SECRET_FILE_MODE)


def _choose_identity(candidates, requested_sha1, is_interactive):
    """Candidate list + --identity / prompt > chosen (sha1, name, serial, expiry) or None"""
    if requested_sha1:
        wanted = requested_sha1.replace(" ", "").upper()
        for candidate in candidates:
            if candidate[0] == wanted:
                return candidate
        print_error(f"No valid Apple Distribution identity with SHA-1 {wanted}")
        return None
    if not is_interactive:
        print_error("Several identities may match; pass --identity <SHA-1> in non-interactive mode.")
        return None
    while True:
        answer = input(f"Pick the certificate to reuse [1-{len(candidates)}] (q to quit): ").strip().lower()
        if answer in ("q", "quit", ""):
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(candidates):
            return candidates[int(answer) - 1]
        print_warning("Enter one of the numbers above.")


def _print_certificate_next_steps(output_path, password_path):
    print("")
    print(f"{GREEN}✓ Exported one identity{NC}")
    print(f"  • .p12 file:      {output_path} (mode 600)")
    print(f"  • password file:  {password_path} (mode 600)")
    print("")
    print(f"{YELLOW}Set these GitHub Secrets:{NC}")
    print(f"  • APPLE_CERTIFICATE_BASE64    ← base64 -i \"{output_path}\" | pbcopy")
    print(f"  • APPLE_CERTIFICATE_PASSWORD  ← pbcopy < \"{password_path}\"")
    print("")
    print("  The provisioning profile must be signed with this same certificate")
    print("  (Apple Developer → Profiles → edit → pick the certificate with this expiry).")
    print("  Never commit these files; delete them after saving the secrets somewhere safe.")


def cmd_export_certificate(argv):
    """Reuse path: list identities > pick one > export only it to .p12 + password file (mode 600)"""
    global DRY_RUN
    parser = argparse.ArgumentParser(
        prog="testflight-wizard.py export-certificate",
        description="Export one existing Apple Distribution identity to a .p12 (no certificate is created or revoked)",
    )
    parser.add_argument("--identity", help="SHA-1 of the identity to export (from security find-identity)")
    parser.add_argument("--output", default=DEFAULT_CERTIFICATE_OUTPUT, help="Path of the .p12 to create (default: ~/Downloads/apple_distribution.p12)")
    parser.add_argument("--keychain", help="Keychain file to read instead of the default search list")
    parser.add_argument("--dry-run", action="store_true", help="List and pick without writing any file")
    parser.add_argument("--non-interactive", action="store_true", help="Never prompt; requires --identity")
    options = parser.parse_args(argv)
    DRY_RUN = options.dry_run

    if sys.platform != "darwin":
        print_error("export-certificate needs macOS (it reads the login keychain).")
        return 1

    output_path = os.path.abspath(os.path.expanduser(options.output))
    password_path = output_path + CERTIFICATE_PASSWORD_SUFFIX
    for path in (output_path, password_path):
        if os.path.exists(path):
            print_error(f"Already exists, not overwriting: {path} (choose another --output)")
            return 1

    # Valid distribution identities (find-identity) joined with keychain refs (Security framework)
    print_step("Looking for Apple Distribution identities with a private key...")
    try:
        valid_identities = list_valid_distribution_identities(options.keychain)
        keychain = _KeychainIdentities(options.keychain)
    except (OSError, RuntimeError) as error:
        print_error(f"Could not read the keychain: {error}")
        return 1

    try:
        candidates = []
        for sha1, name in valid_identities:
            if sha1 in keychain.identity_by_sha1:
                serial, expiry = describe_certificate(keychain.identity_by_sha1[sha1][1])
                candidates.append((sha1, name, serial, expiry))
        if not candidates:
            print_error("No valid Apple Distribution identity with a private key in this keychain.")
            print_info("Create one with the wizard's certificate step, or import the .p12 from the Mac that made it.")
            return 1

        for number, (sha1, name, serial, expiry) in enumerate(candidates, 1):
            print(f"  {number}) {name}")
            print(f"     SHA-1 {sha1}  serial {serial}  expires {expiry}")
        print_info("Match the expiry date with the Certificates list on developer.apple.com.")

        chosen = _choose_identity(candidates, options.identity, not options.non_interactive)
        if not chosen:
            return 1
        print_info(f"Exporting only: {chosen[1]} (SHA-1 {chosen[0]})")
        print_info("macOS may ask for your login password to allow the private key export.")
        sys.stdout.flush()

        if DRY_RUN:
            _write_secret_file(output_path, b"")
            _write_secret_file(password_path, b"")
            return 0

        password = secrets.token_urlsafe(CERTIFICATE_PASSWORD_BYTES)
        try:
            pkcs12_bytes = keychain.export_pkcs12(chosen[0], password)
        except RuntimeError as error:
            print_error(str(error))
            return 1
        _write_secret_file(output_path, pkcs12_bytes)
        _write_secret_file(password_path, password.encode("utf-8"))
        _print_certificate_next_steps(output_path, password_path)
        return 0
    finally:
        keychain.close()


# Completion message
def print_completion():
    # Encryption setting display text
    if USES_NON_EXEMPT_ENCRYPTION == "true":
        encryption_display = "Standard encryption (true)"
    else:
        encryption_display = "None - HTTPS only (false)"

    print("")
    print(f"{GREEN}╔════════════════════════════════════════════════════════════════╗{NC}")
    print(f"{GREEN}║          🎉 iOS TestFlight deployment setup complete! 🎉       ║{NC}")
    print(f"{GREEN}╚════════════════════════════════════════════════════════════════╝{NC}")
    print("")
    print(f"{YELLOW}★ Wizard-first architecture ★{NC}")
    print("  Setup is complete. The workflows use these files as they are.")
    print("")
    print(f"{CYAN}Files created or modified:{NC}")
    print("  ✅ ios/Gemfile                    (Fastlane dependencies)")
    print("  ✅ ios/fastlane/Fastfile          (TestFlight upload) ★ used directly by the workflow")
    print("  ✅ ios/ExportOptions.plist        (IPA export settings) ★ key file")
    print("  ✅ ios/Runner.xcodeproj           (Manual Signing on Release/Profile) ★ key file")
    print("  ✅ ios/Runner/Info.plist          (encryption setting)")
    print("")
    print(f"{CYAN}Configured values:{NC}")
    print(f"  • Bundle ID: {BUNDLE_ID}")
    print(f"  • Team ID: {TEAM_ID}")
    print(f"  • Profile Name: {PROFILE_NAME}")
    print("  • Code Sign Style: Manual (Release, Profile) / Debug unchanged")
    print(f"  • Encryption: {encryption_display}")
    print("")
    print(f"{CYAN}Build pipeline:{NC}")
    print("  1. flutter build ios --no-codesign")
    print("  2. xcodebuild archive")
    print("  3. xcodebuild -exportArchive (uses ExportOptions.plist)")
    print("  4. fastlane upload_testflight (uses the lane in Fastfile)")
    print("")
    print(f"{YELLOW}Next steps:{NC}")
    print("  1. Set up GitHub Secrets:")
    print("     • APPLE_CERTIFICATE_BASE64")
    print("     • APPLE_CERTIFICATE_PASSWORD")
    print("     • APPLE_PROVISIONING_PROFILE_BASE64")
    print("     • IOS_PROVISIONING_PROFILE_NAME")
    print("     • APP_STORE_CONNECT_API_KEY_ID")
    print("     • APP_STORE_CONNECT_ISSUER_ID")
    print("     • APP_STORE_CONNECT_API_KEY_BASE64")
    print("")
    print("  2. Commit the changes:")
    print("     git add ios/")
    print('     git commit -m "chore: set up iOS TestFlight deployment"')
    print("")
    print("  3. Push to the deploy branch to test the build")
    print("")
    print("🎛️  Deploy mode (optional):")
    print("   Set IOS_DEPLOY_MODE in the GitHub repo Variables to choose the default deploy scope.")
    print("     store_only    : upload to TestFlight only (default)")
    print("     store_prepare : stop just before App Store submission (a person clicks Add for Review in ASC)")
    print("     store_submit  : submit for App Store review automatically (available after the first release is done by hand)")
    print("   When you run the workflow manually, the deploy_mode input overrides this variable.")


# ===================================================================
# Main
# ===================================================================

# >>> 공통 블록: 인자 계약 (identical in testflight/playstore — compared by _shared/check-consistency.py)
# ===================================================================
# Shared argument contract (named flags canonical + old positional compatibility)
# ===================================================================
# **Named flags** are canonical. As positional arguments grew to 10, order mistakes
# became common (especially the password slot), and the command alone did not show what was passed.
#
# Old positional calls are still accepted — commands the wizard HTML already generated and users
# copied are in positional form. Both work.
#
#   new:  setup --project-path /p --bundle-id com.x.y --team-id ABC123 ...
#   old:  setup /p com.x.y ABC123 "Profile Name"
#
# firebase has no history of positional calls, so it takes the same flags via argparse.
# ===================================================================

COMMON_FLAGS = ("--dry-run", "--non-interactive", "--no-backup")


def normalize_params(params, order):
    """Accept named flags and positional arguments together and normalize to (positional list, options dict).

    order: tuple of flag names matching the positional order
           e.g. ("project-path", "bundle-id", "team-id", "profile-name")
    Supported forms: --key value / --key=value / boolean flags (COMMON_FLAGS)
    """
    named, positional = {}, []
    opts = {"dry_run": False, "non_interactive": False, "backup": True}
    i = 0
    while i < len(params):
        tok = params[i]
        if tok in COMMON_FLAGS:
            if tok == "--dry-run":
                opts["dry_run"] = True
            elif tok == "--non-interactive":
                opts["non_interactive"] = True
            else:
                opts["backup"] = False
            i += 1
            continue
        if tok.startswith("--"):
            key, _, inline = tok[2:].partition("=")
            if inline:
                named[key] = inline
                i += 1
            else:
                if i + 1 >= len(params):
                    print_error(f"--{key} needs a value.")
                    sys.exit(1)
                named[key] = params[i + 1]
                i += 2
            if key not in order:
                print_error(f"Unknown option: --{key}")
                print(f"Available: {', '.join('--' + k for k in order)}")
                sys.exit(1)
            continue
        positional.append(tok)
        i += 1

    if named:
        # If any named flag is present, treat it as named style and reorder by order.
        # Missing slots are filled with empty strings so the existing validation catches them.
        merged = [named.get(k, "") for k in order]
        # With mixed positional arguments (partial migration), fill empty slots from the front
        for value in positional:
            for idx in range(len(merged)):
                if not merged[idx]:
                    merged[idx] = value
                    break
        return merged, opts

    return positional, opts
# <<< 공통 블록: 인자 계약


def cmd_setup(params):
    print("")
    print(f"{CYAN}╔════════════════════════════════════════════════════════════════╗{NC}")
    print(f"{CYAN}║       Flutter iOS TestFlight setup script                      ║{NC}")
    print(f"{CYAN}╚════════════════════════════════════════════════════════════════╝{NC}")
    print("")

    # Check help options
    if params and params[0] in ("-h", "--help"):
        show_help()
        sys.exit(0)

    # Normalize named flags → positional (both old and new call forms supported)
    global DRY_RUN, NO_BACKUP
    params, cli_opts = normalize_params(params, ("project-path", "bundle-id", "team-id", "profile-name", "uses-encryption"))
    DRY_RUN = cli_opts["dry_run"]
    NO_BACKUP = not cli_opts["backup"]
    if DRY_RUN:
        print(f"{YELLOW}⚠️  dry-run mode — no files are created or changed.{NC}")
        print("")

    # Validate parameters
    validate_params(params)

    print(f"{BLUE}Project path:{NC} {PROJECT_PATH}")
    print(f"{BLUE}Bundle ID:{NC} {BUNDLE_ID}")
    print(f"{BLUE}Team ID:{NC} {TEAM_ID}")
    print(f"{BLUE}Profile Name:{NC} {PROFILE_NAME}")
    print(f"{BLUE}Uses encryption:{NC} {USES_NON_EXEMPT_ENCRYPTION}")
    print("")

    # Find the template directory
    find_template_dir()

    # Create files
    create_gemfile()
    create_fastfile()
    create_export_options_plist()
    update_gitignore()
    # (same as sh's set -e: exit at once with that exit code on failure)
    rc = patch_xcode_project()
    if rc != 0:
        sys.exit(rc)
    rc = update_info_plist_encryption()
    if rc != 0:
        sys.exit(rc)

    # Done
    print_completion()


def main(argv=None):
    argv = list(sys.argv[1:]) if argv is None else list(argv)

    parser = argparse.ArgumentParser(
        prog="testflight-wizard.py",
        description="Flutter iOS TestFlight setup script",
    )
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser(
        "setup",
        add_help=False,
        help="Create the iOS TestFlight deployment setup (PROJECT_PATH BUNDLE_ID TEAM_ID PROFILE_NAME [USES_ENCRYPTION])",
    )
    subparsers.add_parser(
        "export-certificate",
        add_help=False,
        help="Export one existing Apple Distribution identity to a .p12 (no create or revoke)",
    )

    # Arguments after setup are passed through positionally, like the old sh.
    # (argparse REMAINDER has a known problem swallowing a leading -h etc., so routing is manual)
    if argv and argv[0] == "setup":
        cmd_setup(argv[1:])
        return
    if argv and argv[0] == "export-certificate":
        sys.exit(cmd_export_certificate(argv[1:]))

    if argv:
        parser.parse_args(argv)  # -h/--help and unknown argument handling
    parser.print_help()
    sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
