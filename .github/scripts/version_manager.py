#!/usr/bin/env python3
# ===================================================================
# version_manager.py — project version management (Python port of version_manager.sh)
# ===================================================================
#
# Cross-platform (Windows/macOS/Linux), standard library only — no yq/jq.
# The old version_manager.sh is a shim that delegates here; the call contract is the same:
#   - result on the last stdout line, logs on stderr (works with the workflows' `| tail -n 1`)
#   - commands: get | get-code | increment | increment-code | set | sync | validate
#
# version.yml schema (v4.1.0 SSOT):
#   - the project_types array is the only source (first item is primary)
#   - the singular project_type key is removed: ignored with a warning if present, singular-only legacy fails explicitly
#   - project_paths map supports monorepo subfolders
# ===================================================================

# Lets the macOS default python3 (3.9) start without evaluating `str | None` annotations
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

# \Z: `$` allows a trailing newline ("1.2.3\n"), so it is not used. Leading zeros (01.02.03) are rejected too
VERSION_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z")
VERSION_YML = Path("version.yml")


class VersionError(Exception):
    """Update/read failure. Ends the run with an error message and exit 1, never a success log."""


# ── Project type registry ────────────────────────────────────────────────────
# .github/config/project-types.json: generated copy of projectops src/core/project-types.json, copied with .github/config.
# Read here (not in a separate module) so an older installer that copies only the scripts it knows still works.
REGISTRY_PATH = Path(__file__).resolve().parent.parent / "config" / "project-types.json"


class RegistryMissingError(VersionError):
    """The registry copy is missing or unreadable (config folder deleted or edited)"""


_registry_cache = None


def load_project_types() -> list:
    """Registry entries in detection order (read once per process)"""
    global _registry_cache
    if _registry_cache is None:
        try:
            _registry_cache = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise RegistryMissingError(f"[version] registry missing: .github/config/project-types.json "
                                       f"({error.__class__.__name__}) — run npx projectops to restore it") from error
    return _registry_cache


def project_type_by_id(type_id: str):
    return next((entry for entry in load_project_types() if entry.get("id") == type_id), None)


# ── Logs (stderr — same emoji as .sh) ─────────────────────────────────
def log_info(msg): print(f"ℹ️  {msg}", file=sys.stderr)
def log_success(msg): print(f"✅ {msg}", file=sys.stderr)
def log_error(msg): print(f"❌ {msg}", file=sys.stderr)
def log_warning(msg): print(f"⚠️  {msg}", file=sys.stderr)
def log_debug(msg):
    if os.environ.get("DEBUG") == "true":
        print(f"🔍 DEBUG: {msg}", file=sys.stderr)


# ── File read/write (byte-preserving — newlines and encoding untouched) ─────────────
def read_text(path: Path) -> str:
    """Read without newline conversion (CRLF kept). A BOM character is kept too."""
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise VersionError(f"Could not read {path.as_posix()}: {e}")


def write_text(path: Path, content: str) -> bool:
    """Write without newline conversion. If content is already the same, skip and return False (idempotent — no mtime/diff noise)."""
    data = content.encode("utf-8")
    try:
        if path.is_file() and path.read_bytes() == data:
            return False
        path.write_bytes(data)
    except OSError as e:
        raise VersionError(f"Could not write {path.as_posix()}: {e} (check file permissions)")
    return True


def detect_eol(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def split_lines(text: str) -> list:
    """Split lines keeping the newline at the end of each. ''.join(result) == text always holds."""
    return [p for p in re.split(r"(?<=\n)", text) if p != ""]


def split_eol(piece: str):
    """Split one line piece into (body, newline)."""
    if piece.endswith("\r\n"):
        return piece[:-2], "\r\n"
    if piece.endswith("\n"):
        return piece[:-1], "\n"
    return piece, ""


def yml_lines():
    # Newlines and the first-line BOM are stripped only for reading (each write function preserves them)
    text = read_text(VERSION_YML)
    if text.startswith("\ufeff"):
        text = text[1:]
    return [split_eol(p)[0] for p in split_lines(text)]


def _unquote(value: str) -> str:
    """Strip surrounding whitespace and one layer of quotes (" or ')."""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_project_types() -> list:
    """Read project_types. Supported forms: inline ["a","b"] and block list (- a). Missing -> [].

    Unsupported notation is reported as an error instead of silently becoming basic (#684).
    """
    if not VERSION_YML.is_file():
        return []
    lines = yml_lines()
    for idx, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        m = re.match(r"^project_types:[ \t]*(.*?)[ \t]*$", line)
        if not m:
            continue
        rest = m.group(1)
        if rest.startswith("["):
            inline = re.match(r"^\[([^\]]*)\][ \t]*(#.*)?$", rest)
            if not inline:
                raise VersionError("version.yml project_types supports only a one-line array ([\"a\", \"b\"]) or a block list (- a).")
            return [_unquote(t) for t in inline.group(1).split(",") if t.strip()]
        if rest and not rest.startswith("#"):
            raise VersionError(f"Unsupported version.yml project_types notation: '{rest}' (use an array or a block list)")
        # Empty value: read the block list on the following lines
        types = []
        for nxt in lines[idx + 1:]:
            if not nxt.strip() or nxt.lstrip().startswith("#"):
                continue
            item = re.match(r"^\s*-[ \t]+(.*?)[ \t]*$", nxt)
            if not item:
                break
            raw = item.group(1)
            # Strip end-of-line comments after quoted values ("node"  # note) and after unquoted values
            qm = re.match(r"^(\"[^\"]*\"|'[^']*')[ \t]*(#.*)?$", raw)
            types.append(_unquote(qm.group(1)) if qm else re.sub(r"[ \t]+#.*$", "", raw).strip())
        return [t for t in types if t]
    return []


def parse_legacy_single_type() -> str:
    """Pre-v4.1.0 singular project_type key (for detection only — the value is not used)."""
    for line in yml_lines():
        if line.lstrip().startswith("#"):
            continue
        m = re.match(r"^project_type:\s*[\"']?([A-Za-z0-9_-]+)", line)
        if m:
            return m.group(1)
    return ""


def _ensure_inside_repo(path_str: str, t: str) -> str:
    """Reject project_paths values pointing outside the repo — version file writes must not touch files outside it (#673)."""
    p = Path(path_str)
    if p.is_absolute() or ".." in p.parts:
        raise VersionError(f"version.yml project_paths.{t} must be a relative path inside the repository: '{path_str}'")
    root = Path.cwd().resolve()
    try:
        # Compare after resolve to also catch symlinks pointing outside the repo
        (root / p).resolve().relative_to(root)
    except ValueError:
        raise VersionError(f"version.yml project_paths.{t} points outside the repository: '{path_str}'")
    return path_str


def get_type_path(t: str) -> str:
    """project_paths.<type> — '.' when the key is missing (legacy: repo root). Double-quoted, single-quoted or unquoted values all work."""
    in_paths = False
    for line in yml_lines():
        if line.lstrip().startswith("#") or not line.strip():
            continue
        pm = re.match(r"^project_paths:[ \t]*(.*?)[ \t]*$", line)
        if pm:
            rest = pm.group(1)
            if rest and not rest.startswith("#"):
                raise VersionError(f"Unsupported version.yml project_paths notation: '{rest}' (use a block map 'type: path')")
            in_paths = True
            continue
        if in_paths:
            if re.match(r"^\S", line):
                break
            m = re.match(r"^\s+([A-Za-z0-9_-]+):[ \t]*(\"[^\"]*\"|'[^']*'|[^#\s]*)[ \t]*(#.*)?$", line)
            if not m:
                raise VersionError(f"Could not read version.yml project_paths entry: '{line.strip()}' (use the type: path form)")
            if m.group(1) == t:
                return _ensure_inside_repo(_unquote(m.group(2)) or ".", t)
    return "."


def get_yml_version():
    """Read the version: value. A v prefix is allowed (normalized); unreadable -> None (never replaced with 0.0.0 — #678)."""
    for line in yml_lines():
        if line.lstrip().startswith("#"):
            continue
        m = re.match(r"^version:\s*[\"']?[vV]?([0-9][0-9.]*)", line)
        if m:
            return m.group(1)
    return None


def set_yml_field(pattern: str, new_line_fn):
    """Replace the first line matching pattern with new_line_fn(match). Returns whether it matched. Newlines and BOM are preserved."""
    text = read_text(VERSION_YML)
    # The first-line BOM is excluded only for matching and written back as is
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    pieces = split_lines(text[len(bom):])
    for i, piece in enumerate(pieces):
        body, eol = split_eol(piece)
        if body.lstrip().startswith("#"):
            continue
        m = re.match(pattern, body)
        if m:
            pieces[i] = new_line_fn(m) + eol
            write_text(VERSION_YML, bom + "".join(pieces))
            return True
    return False


# ── Config read (.sh read_version_config equivalent, v4.1.0 SSOT) ───────────
class Config:
    def __init__(self, require_version=True):
        if not VERSION_YML.is_file():
            log_error("version.yml not found!")
            sys.exit(1)

        log_debug("Parsing version.yml (stdlib)")

        self.types = parse_project_types()
        legacy = parse_legacy_single_type()

        if self.types:
            if legacy:
                log_warning("The singular project_type key is ignored since v4.1.0 — remove that line from version.yml (the project_types array is the only source)")
            self.primary = self.types[0]
        elif legacy:
            log_error("version.yml uses the pre-v4.1.0 format (only the singular project_type key exists).")
            log_error("To migrate: delete the project_type line and replace it with a project_types array.")
            log_error(f'  e.g. project_type: "{legacy}"  →  project_types: ["{legacy}"]')
            sys.exit(1)
        else:
            self.primary = "basic"

        current = get_yml_version()
        if current is None:
            if require_version:
                log_error('Could not read the version value from version.yml. A `version: "x.y.z"` line is required.')
                sys.exit(1)
            current = "0.0.0"  # placeholder unused by version_code-only commands
        self.current_version = current
        # Commands that only read version.yml (get-option, get-types, validate, get-code) work without the registry
        try:
            self._version_file = self._resolve_version_file()
            self._registry_error = None
        except RegistryMissingError as error:
            self._version_file = None
            self._registry_error = error

        log_info("Project settings:")
        if self.types:
            log_info(f"  Types (array): {','.join(self.types)}")
        log_info(f"  Type (primary): {self.primary}")
        log_info(f"  Version file (primary): {self._version_file or 'unknown (registry missing)'}")
        log_info(f"  Current version: {self.current_version}")

    @property
    def version_file(self) -> str:
        """Primary version file; raises the registry error when it could not be resolved"""
        if self._registry_error:
            raise self._registry_error
        return self._version_file

    def _resolve_version_file(self) -> str:
        handler = version_format_handler(self.primary)
        return handler.resolve_file(get_type_path(self.primary)) if handler else "version.yml"  # basic and unknown types


# ── Version utilities ────────────────────────────────────────────────────────
def validate_version(version: str) -> bool:
    if VERSION_RE.match(version or ""):
        return True
    log_error(f"Invalid version format: '{version}' (must be x.y.z)")
    return False


def increment_patch(version: str) -> str:
    major, minor, patch = version.split(".")
    return f"{major}.{minor}.{int(patch) + 1}"


def increment_version(version: str, bump: str = "patch") -> str:
    """bump: 'major'|'minor'|'patch'. Omitted -> patch increment as before (backward compatible)."""
    major, minor, patch = version.split(".")
    if bump == "major":
        return f"{int(major) + 1}.0.0"
    if bump == "minor":
        return f"{major}.{int(minor) + 1}.0"
    return f"{major}.{minor}.{int(patch) + 1}"


def higher_version(v1: str, v2: str) -> str:
    a = [int(x) for x in v1.split(".")[:3]]
    b = [int(x) for x in v2.split(".")[:3]]
    return v1 if a >= b else v2


# ── version_code ─────────────────────────────────────────────────────
def get_version_code() -> int:
    if not VERSION_YML.is_file():
        log_warning("version.yml not found. Returning default 1")
        return 1
    for line in yml_lines():
        if line.lstrip().startswith("#"):
            continue
        m = re.match(r"^version_code:\s*([0-9]+)", line)
        if m:
            log_debug(f"Current version_code: {m.group(1)}")
            return int(m.group(1))
    # Field missing -> add after the version line (initial value 1)
    log_warning("No version_code field. Adding it automatically (initial value: 1)")
    text = read_text(VERSION_YML)
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    body_text = text[len(bom):]
    eol = detect_eol(body_text)
    new_line = "version_code: 1 # app build number" + eol
    pieces = split_lines(body_text)
    for i, piece in enumerate(pieces):
        if not piece.lstrip().startswith("#") and re.match(r"^version:", piece):
            if not piece.endswith("\n"):  # last line has no newline: add one first so it does not join the previous line
                pieces[i] = piece + eol
            pieces.insert(i + 1, new_line)
            break
    else:
        if pieces and not pieces[-1].endswith("\n"):
            pieces[-1] += eol
        pieces.append(new_line)
    write_text(VERSION_YML, bom + "".join(pieces))
    log_success("Added version_code field: 1")
    return 1


def set_version_code(new_code: int):
    replaced = set_yml_field(
        r"^version_code:\s*[0-9]+",
        lambda m: f"version_code: {new_code} # app build number",
    )
    if not replaced:
        get_version_code()  # creates the field
        set_yml_field(r"^version_code:\s*[0-9]+", lambda m: f"version_code: {new_code} # app build number")


def increment_version_code() -> int:
    current = get_version_code()
    new_code = current + 1
    log_info(f"VERSION_CODE increment: {current} → {new_code}")
    set_version_code(new_code)
    log_success(f"VERSION_CODE updated: {new_code}")
    return new_code


# ── Per-file version read/write helpers ────────────────────────────────────────
def read_json(path: Path):
    """Read a JSON object. BOM allowed; broken JSON or a non-object top level raises VersionError (#683)."""
    text = read_text(path)
    try:
        obj = json.loads(text.lstrip("\ufeff"))
    except ValueError as e:
        raise VersionError(f"Could not read {path.as_posix()}: {e} (check the JSON syntax and merge conflict markers)")
    if not isinstance(obj, dict):
        raise VersionError(f"Could not read {path.as_posix()}: the top level is not a JSON object")
    return obj


# JSON is not rewritten with json.dumps; only the string span of the version value is replaced.
# Rewriting would change tabs/4-space indent, one-line arrays, trailing newline and CRLF.
def _json_ws(t: str, i: int) -> int:
    while i < len(t) and t[i] in " \t\r\n":
        i += 1
    return i


def _json_string_end(t: str, i: int) -> int:
    i += 1
    while t[i] != '"':
        i += 2 if t[i] == "\\" else 1
    return i + 1


def _json_value_end(t: str, i: int) -> int:
    """End position of the value starting at i. Only for text already validated by json.loads."""
    i = _json_ws(t, i)
    c = t[i]
    if c == '"':
        return _json_string_end(t, i)
    if c in "{[":
        close = "}" if c == "{" else "]"
        i += 1
        while True:
            i = _json_ws(t, i)
            if t[i] == close:
                return i + 1
            if t[i] == ",":
                i += 1
                continue
            if c == "{":
                i = _json_ws(t, _json_string_end(t, i)) + 1  # skip the key and colon
            i = _json_value_end(t, i)
    j = i
    while j < len(t) and t[j] not in ",}] \t\r\n":
        j += 1
    return j


def _json_member_span(t: str, obj_start: int, key: str):
    """(start, end) of key's value in the object at obj_start. Duplicate keys use the last one, like json.loads."""
    i = _json_ws(t, obj_start) + 1
    found = None
    while True:
        i = _json_ws(t, i)
        if t[i] == "}":
            return found
        if t[i] == ",":
            i += 1
            continue
        key_end = _json_string_end(t, i)
        name = json.loads(t[i:key_end])
        i = _json_ws(t, key_end) + 1
        vs = _json_ws(t, i)
        ve = _json_value_end(t, vs)
        if name == key:
            found = (vs, ve)
        i = ve


def json_set_string(text: str, keys: list, new_value: str):
    """New text with the string value at the keys path replaced. None if the path is missing or not a string."""
    vs = _json_ws(text, 1 if text.startswith("\ufeff") else 0)
    ve = vs
    for key in keys:
        if text[vs] != "{":
            return None
        span = _json_member_span(text, vs, key)
        if span is None:
            return None
        vs, ve = span
    if text[vs] != '"':
        return None
    return text[:vs] + json.dumps(new_value, ensure_ascii=False) + text[ve:]


def json_rebuild(text: str, obj) -> str:
    """Fallback used only when a key must be inserted. Follows the original indent, newlines, trailing newline and BOM as far as possible."""
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    body = text[len(bom):]
    indents = re.findall(r"^([ \t]+)\S", body, re.MULTILINE)
    indent = min(indents, key=len) if indents else "  "
    eol = detect_eol(body)
    out = json.dumps(obj, indent=indent, ensure_ascii=False)
    if eol != "\n":
        out = out.replace("\n", eol)
    if body.endswith("\n"):
        out += eol
    return bom + out


def set_json_version(path: Path, keys: list, new_version: str) -> bool:
    """Set the keys path (e.g. ["version"], ["expo", "version"]) of a JSON file to new_version. Returns whether it changed."""
    obj = read_json(path)  # broken JSON ends here with an error (later scans assume valid JSON)
    text = read_text(path)
    new_text = json_set_string(text, keys, new_version)
    if new_text is None:
        node = obj
        for key in keys[:-1]:
            node = node.setdefault(key, {})
            if not isinstance(node, dict):
                raise VersionError(f"Cannot write version: '{key}' in {path.as_posix()} is not an object")
        node[keys[-1]] = new_version
        new_text = json_rebuild(text, obj)
    return write_text(path, new_text)


SAME, CHANGED, NO_MATCH = "same", "changed", "nomatch"


def sub_file(path: Path, pattern: str, repl, count=0, flags=re.MULTILINE) -> str:
    """Regex replace. Returns CHANGED / SAME (matched but already equal, not written) / NO_MATCH."""
    text = read_text(path)
    new_text, n = re.subn(pattern, repl, text, count=count, flags=flags)
    if not n:
        return NO_MATCH
    return CHANGED if write_text(path, new_text) else SAME


PLIST_EXCLUDED_DIRS = {"Pods", "build", "node_modules", "DerivedData", "Carthage", ".build"}
_PLIST_VERSION_RE = re.compile(r"(<key>CFBundleShortVersionString</key>\s*<string>)([^<]*)(</string>)")
VARIABLE = "variable"


def find_info_plists(ios_dir: Path) -> list:
    """App Info.plist candidates under ios/. Excludes third-party/build output such as Pods and build,
    keeps only files with CFBundleShortVersionString, sorted by shallow path then non-Tests target (#679).
    (Sorting by folder name picks ios/Pods/... or ios/AppTests/... as the project plist)
    """
    found = []
    for plist in ios_dir.rglob("Info.plist"):
        folders = plist.relative_to(ios_dir).parts[:-1]
        if any(part in PLIST_EXCLUDED_DIRS for part in folders):
            continue
        try:
            has_key = "CFBundleShortVersionString" in read_text(plist)
        except VersionError:
            continue
        if has_key:
            found.append(plist)
    return sorted(found, key=lambda f: (len(f.relative_to(ios_dir).parts), "Tests" in f.parent.name, f.as_posix()))


def plist_set_version(path: Path, new_version: str) -> str:
    """Replace the <string> value after the CFBundleShortVersionString key (same line or next line).

    If the value is an Xcode variable such as $(MARKETING_VERSION), leave it and return VARIABLE —
    overwriting it with a literal drifts from MARKETING_VERSION in pbxproj.
    """
    text = read_text(path)
    if not _PLIST_VERSION_RE.search(text):
        return NO_MATCH
    new_text = _PLIST_VERSION_RE.sub(
        lambda m: m.group(0) if m.group(2).startswith("$(") else f"{m.group(1)}{new_version}{m.group(3)}", text)
    if new_text == text:
        return VARIABLE if _PLIST_VERSION_RE.search(text).group(2).startswith("$(") else SAME
    return CHANGED if write_text(path, new_text) else SAME


_PLIST_BUILD_RE = re.compile(r"(<key>CFBundleVersion</key>\s*<string>)([^<]*)(</string>)")


def plist_set_build(path: Path, build: int) -> str:
    """Replace the CFBundleVersion (build number) value. Variables such as $(CURRENT_PROJECT_VERSION) -> VARIABLE (#721)."""
    text = read_text(path)
    m = _PLIST_BUILD_RE.search(text)
    if not m:
        return NO_MATCH
    new_text = _PLIST_BUILD_RE.sub(
        lambda mm: mm.group(0) if mm.group(2).startswith("$(") else f"{mm.group(1)}{build}{mm.group(3)}", text)
    if new_text == text:
        return VARIABLE if m.group(2).startswith("$(") else SAME
    return CHANGED if write_text(path, new_text) else SAME


# Match only when versionCode is followed by a numeric literal (variables like `versionCode rootProject.ext.x` are left alone)
_GRADLE_BUILD_RE = re.compile(r"^([ \t]*versionCode[ \t]*=?[ \t]*)\d+(?=[ \t]*(?://.*)?\r?$)", re.MULTILINE)


# app.json expo.android.versionCode numeric literal (first match only)
_EXPO_VERSION_CODE_RE = re.compile(r'("versionCode"[ \t]*:[ \t]*)\d+')


def sync_expo_build_number(code: int, type_id: str = "react-native-expo"):
    """version.yml version_code > app.json expo.android.versionCode (#1240)

    iOS is out of scope: iOS builds take their number from build_number.py, not version_code.
    """
    app_json = Path(get_type_path(type_id)) / "app.json"
    if not app_json.is_file():
        log_warning(f"react-native-expo: no {app_json.as_posix()} — build number not synced")
        return
    obj = read_json(app_json)
    android = (obj.get("expo") or {}).get("android") if isinstance(obj.get("expo"), dict) else None
    text = read_text(app_json)
    # Existing numeric value: replace in place to keep the file's formatting
    if isinstance(android, dict) and isinstance(android.get("versionCode"), int):
        new_text = _EXPO_VERSION_CODE_RE.sub(lambda m: f"{m.group(1)}{code}", text, count=1)
    # Missing key: insert it (rebuilds the JSON with the file's indent)
    else:
        expo = obj.setdefault("expo", {})
        if not isinstance(expo, dict):
            log_warning(f"react-native-expo: 'expo' in {app_json.as_posix()} is not an object — build number not synced")
            return
        expo_android = expo.setdefault("android", {})
        if not isinstance(expo_android, dict):
            log_warning(f"react-native-expo: 'expo.android' in {app_json.as_posix()} is not an object — build number not synced")
            return
        expo_android["versionCode"] = code
        new_text = json_rebuild(text, obj)
    if write_text(app_json, new_text):
        log_success(f"Build number updated: {app_json.as_posix()} (expo.android.versionCode {code})")


def sync_build_number(cfg: Config, code: int):
    """Apply version.yml version_code to app build numbers (#721): registry version.build_number names the handler per type.

    Stores need the build number to grow every time; if it drifts from version.yml it must be managed by hand.
    Warns only when the target pattern is missing.
    """
    for type_id in (cfg.types or [cfg.primary]):
        handler_name = ((project_type_by_id(type_id) or {}).get("version") or {}).get("build_number")
        if not handler_name:
            continue
        handler = BUILD_NUMBER_HANDLERS.get(handler_name)
        if handler is None:
            raise VersionError(f"[version] unknown build number handler '{handler_name}' for type '{type_id}'")
        handler(code, type_id)


def sync_rn_native_build_number(code: int, type_id: str = "react-native"):
    """version_code > native build numbers (Info.plist CFBundleVersion, android/app/build.gradle versionCode)"""
    p = get_type_path(type_id)
    base = Path(p)
    ios_dir = base / "ios"
    if ios_dir.is_dir():
        plists = find_info_plists(ios_dir)
        if not plists:
            log_warning(f"react-native: no Info.plist found under {p}/ios — iOS build number not synced")
        for plist in plists:
            status = plist_set_build(plist, code)
            if status == CHANGED:
                log_success(f"Build number updated: {plist.as_posix()} (CFBundleVersion {code})")
            elif status == VARIABLE:
                log_warning(f"CFBundleVersion in {plist.as_posix()} is an Xcode variable, so it was not synced — manage it in the Xcode project")
            elif status == NO_MATCH:
                log_warning(f"No CFBundleVersion in {plist.as_posix()}, so the build number could not be synced")
    else:
        log_warning(f"react-native: no {p}/ios directory — skipping build number")
    gradle = base / "android" / "app" / "build.gradle"
    if gradle.is_file():
        status = sub_file(gradle, _GRADLE_BUILD_RE.pattern, lambda m: f"{m.group(1)}{code}")
        if status == CHANGED:
            log_success(f"Build number updated: {gradle.as_posix()} (versionCode {code})")
        elif status == NO_MATCH:
            log_warning(f"No numeric literal versionCode found in {gradle.as_posix()} — build number not synced")
    else:
        log_warning(f"react-native: no {p}/android/app/build.gradle — skipping build number")


# Build number handlers named by the registry (version.build_number)
BUILD_NUMBER_HANDLERS = {
    "rn_native": sync_rn_native_build_number,
    "expo_android_version_code": sync_expo_build_number,
}


# pyproject.toml: only the version key inside the [project] (PEP 621) or [tool.poetry] table is the project version.
# Replacing without regard to tables overwrites version in other tables such as [tool.foo].
TOML_VERSION_TABLES = ("project", "tool.poetry")
_TOML_HEADER_RE = re.compile(r"^[ \t]*\[([^\[\]]+)\][ \t]*(#.*)?$")
_TOML_VERSION_RE = re.compile(r"""^([ \t]*version[ \t]*=[ \t]*)("[^"\r\n]*"|'[^'\r\n]*')(.*)$""", re.DOTALL)


def _toml_version_lines(pieces: list) -> list:
    """Indexes of version lines inside the target tables (in table order)."""
    table = None
    found = []
    for i, piece in enumerate(pieces):
        body, _ = split_eol(piece)
        h = _TOML_HEADER_RE.match(body)
        if h:
            table = re.sub(r"\s+", "", h.group(1))
            continue
        if body.lstrip().startswith("[["):  # array tables ([[x]]) are not targets
            table = None
            continue
        if table in TOML_VERSION_TABLES and _TOML_VERSION_RE.match(body):
            found.append(i)
    return found


def toml_get_version(text: str) -> str:
    pieces = split_lines(text)
    for i in _toml_version_lines(pieces):
        m = re.match(r"^[ \t]*version[ \t]*=[ \t]*[\"'](\d+\.\d+\.\d+)[\"']", split_eol(pieces[i])[0])
        if m:
            return m.group(1)
    return ""


def toml_set_version(path: Path, new_version: str) -> str:
    """Replace the version value in the target table. Quote style and end-of-line comment are kept. Returns CHANGED/SAME/NO_MATCH."""
    pieces = split_lines(read_text(path))
    targets = _toml_version_lines(pieces)
    if not targets:
        return NO_MATCH
    for i in targets:
        body, eol = split_eol(pieces[i])
        m = _TOML_VERSION_RE.match(body)
        quote = m.group(2)[0]
        pieces[i] = f"{m.group(1)}{quote}{new_version}{quote}{m.group(3)}{eol}"
    return CHANGED if write_text(path, "".join(pieces)) else SAME


# Cargo.toml: the version is [package] version, or [workspace.package] version when the package inherits it
# (version.workspace = true) or the manifest is a virtual workspace. Other tables are never written.
_TOML_TABLE_RE = re.compile(r"^[ \t]*\[(.*)\][ \t]*(#.*)?$")
_CARGO_INHERIT_RE = re.compile(r"^[ \t]*version[ \t]*(\.[ \t]*workspace[ \t]*=[ \t]*true|=[ \t]*\{[ \t]*workspace[ \t]*=[ \t]*true)")
_CARGO_NAME_RE = re.compile(r"""^[ \t]*name[ \t]*=[ \t]*["']([^"']+)["']""")
_CARGO_SKIPPED_DIRS = {"target", "node_modules", "vendor"}


def _cargo_scan(manifest: Path) -> dict:
    """Lines, package name and version line indexes of one manifest. Multi-line strings are skipped."""
    info = {"pieces": split_lines(read_text(manifest)), "name": "", "package": None, "workspace.package": None,
            "has_package": False, "is_workspace": False, "inherits": False}
    table, quote = "", None
    for i, piece in enumerate(info["pieces"]):
        body = split_eol(piece)[0].lstrip("\ufeff")
        if quote:
            if body.count(quote) % 2:
                quote = None
            continue
        if body.lstrip().startswith("#"):
            continue
        header = _TOML_TABLE_RE.match(body)
        if header:
            table = re.sub(r"\s+", "", header.group(1))
            info["has_package"] |= table == "package"
            info["is_workspace"] |= table == "workspace" or table.startswith("workspace.")
            continue
        quote = next((q for q in ('"""', "'''") if body.count(q) % 2), None)
        if table in ("package", "workspace.package") and _TOML_VERSION_RE.match(body):
            info[table] = i
        if table == "package":
            name = _CARGO_NAME_RE.match(body)
            if name:
                info["name"] = name.group(1)
            info["inherits"] |= bool(_CARGO_INHERIT_RE.match(body))
    return info


def _cargo_version_target(manifest: Path):
    """(manifest holding the version, "package" or "workspace.package"), or None when there is no version key"""
    info = _cargo_scan(manifest)
    if info["package"] is not None:
        return manifest, "package"
    if not info["inherits"]:
        return (manifest, "workspace.package") if info["workspace.package"] is not None else None
    # Inherited: the nearest workspace root, this file or a parent folder inside the repository
    for folder in (manifest.parent, *manifest.parent.parents):
        candidate = folder / "Cargo.toml"
        if candidate.is_file():
            root = _cargo_scan(candidate)
            if root["is_workspace"]:
                return (candidate, "workspace.package") if root["workspace.package"] is not None else None
    return None


def _cargo_inheriting_packages(root: Path) -> list:
    """Names of the packages that take their version from the workspace at root"""
    names = []
    for folder, subfolders, files in os.walk(root.parent):
        subfolders[:] = [d for d in subfolders if d not in _CARGO_SKIPPED_DIRS and not d.startswith(".")]
        if "Cargo.toml" not in files:
            continue
        manifest = Path(folder) / "Cargo.toml"
        info = _cargo_scan(manifest)
        if manifest != root and info["is_workspace"]:  # a separate workspace with its own version
            subfolders[:] = []
        elif info["inherits"] and info["name"]:
            names.append(info["name"])
    return names


def _cargo_lock_set(lock: Path, names: list, new_version: str) -> str:
    """Set the version of the project's own packages (entries without a source line). Returns CHANGED/SAME/NO_MATCH."""
    pieces = split_lines(read_text(lock))
    entries, entry = [], None
    for i, piece in enumerate(pieces):
        body = split_eol(piece)[0]
        if body.startswith("["):
            entry = {} if body.strip() == "[[package]]" else None
            if entry is not None:
                entries.append(entry)
            continue
        if entry is None:
            continue
        field = re.match(r'^(name|version|source) = "([^"]*)"', body)
        if field:
            entry[field.group(1)] = field.group(2)
            entry[field.group(1) + "_line"] = i
    renamed, found = [], False
    for name in names:
        own = [e for e in entries if e.get("name") == name and "source" not in e and "version" in e]
        if len(own) != 1:
            log_warning(f"rust: {len(own)} local entries named '{name}' in {lock.as_posix()} — not synced")
            continue
        found = True
        old, i = own[0]["version"], own[0]["version_line"]
        if old != new_version:
            pieces[i] = f'version = "{new_version}"' + split_eol(pieces[i])[1]
            renamed.append((name, old))
    if not found:
        return NO_MATCH
    content = "".join(pieces)
    # Dependency lists name a version only when the name is ambiguous ("name 1.0.0")
    for name, old in renamed:
        content = content.replace(f'"{name} {old}"', f'"{name} {new_version}"')
    return CHANGED if write_text(lock, content) else SAME


def _sync_cargo(type_name: str, base_dir: Path, type_path: str, new_version: str):
    manifest = base_dir / "Cargo.toml"
    if not manifest.is_file():
        log_warning(f"rust: no {type_path}/Cargo.toml — skipping")
        return
    target = _cargo_version_target(manifest)
    if target is None:
        log_warning(f"rust: no version in [package]/[workspace.package] for {manifest.as_posix()} — not synced, none is added")
        return
    holder, table = target
    info = _cargo_scan(holder)
    pieces, i = info["pieces"], info[table]
    body, eol = split_eol(pieces[i])
    m = _TOML_VERSION_RE.match(body)
    quote = m.group(2)[0]
    pieces[i] = f"{m.group(1)}{quote}{new_version}{quote}{m.group(3)}{eol}"
    if write_text(holder, "".join(pieces)):
        log_success(f"Updated: {holder.as_posix()} ([{table}] version)")

    # cargo --locked fails while the lock file still has the old version of the project's own packages
    lock = next((folder / "Cargo.lock" for folder in (holder.parent, *holder.parent.parents)
                 if (folder / "Cargo.lock").is_file()), None)
    if lock is None:
        return
    names = [info["name"]] if table == "package" else _cargo_inheriting_packages(holder)
    if _cargo_lock_set(lock, [n for n in names if n], new_version) == CHANGED:
        log_success(f"Updated: {lock.as_posix()}")


def get_project_file_version(cfg: Config) -> str:
    vf = Path(cfg.version_file)
    if cfg.primary == "basic" or not vf.is_file():
        return cfg.current_version

    handler = version_format_handler(cfg.primary)
    try:
        v = handler.read_version(vf) if handler else cfg.current_version
    except (OSError, ValueError, VersionError) as e:
        log_warning(f"Failed to read project file ({vf}): {e}")
        v = ""

    if not v:
        v = cfg.current_version
    log_debug(f"Project file version: '{v}'")
    return v


# ── Per-type sync (.sh sync_for_type equivalent) ─────────────────────────────
def _gradle_files(base_dir: Path) -> list:
    # equivalent of find -maxdepth 2 -name build.gradle
    return sorted(
        set(base_dir.glob("build.gradle")) | set(base_dir.glob("*/build.gradle"))
        | set(base_dir.glob("build.gradle.kts")) | set(base_dir.glob("*/build.gradle.kts"))
    )


def _rn_native_files(base_dir: Path) -> list:
    ios_dir = base_dir / "ios"
    plists = find_info_plists(ios_dir) if ios_dir.is_dir() else []
    return plists + [base_dir / "android" / "app" / "build.gradle"]


def _sync_spring(type_name: str, base_dir: Path, type_path: str, new_version: str):
    if not base_dir.is_dir():
        log_warning(f"spring: no {type_path} directory — skipping")
        return
    candidates = _gradle_files(base_dir)
    if not candidates:
        reason = "Maven is not supported, pom.xml is left as it is" if (base_dir / "pom.xml").is_file() else "skipping"
        log_warning(f"spring: no build.gradle(.kts) in {type_path} — {reason}")
    for gradle in candidates:
        # Only fix `version = '...'` at line start (project version assignment). Without the anchor it would
        # overwrite other assignments such as ext.kotlin_version = '1.9.0' or comments and break the build.
        results = {
            sub_file(gradle, r"^([ \t]*version[ \t]*=[ \t]*)'[^']*'", lambda m: f"{m.group(1)}'{new_version}'"),
            sub_file(gradle, r'^([ \t]*version[ \t]*=[ \t]*)"[^"]*"', lambda m: f'{m.group(1)}"{new_version}"'),
        }
        if CHANGED in results:
            log_success(f"Updated: {gradle.as_posix()}")
        elif results == {NO_MATCH}:
            log_warning(f"spring: no version assignment found in {gradle.as_posix()} — not synced")


def _sync_flutter(type_name: str, base_dir: Path, type_path: str, new_version: str):
    pubspec = base_dir / "pubspec.yaml"
    if not pubspec.is_file():
        log_warning(f"flutter: no {type_path}/pubspec.yaml — skipping")
        return
    code = get_version_code()
    # Replace only the value and keep the end-of-line comment (version: 1.2.3+7 # rel)
    status = sub_file(
        pubspec, r"^(version:[ \t]*)[^\s#]*([ \t]*#[^\r\n]*)?",
        lambda m: f"{m.group(1)}{new_version}+{code}{m.group(2) or ''}", count=1)
    if status == CHANGED:
        log_success(f"Updated: {pubspec.as_posix()}")


def _sync_package_json(type_name: str, base_dir: Path, type_path: str, new_version: str):
    package_json = base_dir / "package.json"
    if not package_json.is_file():
        log_warning(f"{type_name}: no {type_path}/package.json — skipping")
        return
    if set_json_version(package_json, ["version"], new_version):
        log_success(f"Updated: {package_json.as_posix()}")


def _sync_python(type_name: str, base_dir: Path, type_path: str, new_version: str):
    toml = base_dir / "pyproject.toml"
    if not toml.is_file():
        log_warning(f"python: no {type_path}/pyproject.toml — skipping")
        return
    status = toml_set_version(toml, new_version)
    if status == CHANGED:
        log_success(f"Updated: {toml.as_posix()}")
    elif status == NO_MATCH:
        log_warning(f"python: no version found in [project]/[tool.poetry] of {toml.as_posix()} — not synced")


def _sync_react_native(type_name: str, base_dir: Path, type_path: str, new_version: str):
    # iOS Info.plist (Xcode variables left alone) > Android build.gradle versionName
    ios_dir = base_dir / "ios"
    if ios_dir.is_dir():
        plists = find_info_plists(ios_dir)
        if not plists:
            log_warning(f"react-native: no Info.plist with CFBundleShortVersionString found under {type_path}/ios — iOS version not synced")
        for plist in plists:
            status = plist_set_version(plist, new_version)
            if status == CHANGED:
                log_success(f"Updated: {plist.as_posix()}")
            elif status == VARIABLE:
                log_warning(f"The version in {plist.as_posix()} is an Xcode variable (MARKETING_VERSION), so it was not synced — manage it in the Xcode project")
    else:
        log_warning(f"react-native: no {type_path}/ios directory — skipping")
    gradle = base_dir / "android" / "app" / "build.gradle"
    if gradle.is_file():
        if sub_file(gradle, r'versionName "[^"]*"', f'versionName "{new_version}"') == CHANGED:
            log_success(f"Updated: {gradle.as_posix()}")
    else:
        log_warning(f"react-native: no {type_path}/android/app/build.gradle — skipping")


def _sync_expo(type_name: str, base_dir: Path, type_path: str, new_version: str):
    app_json = base_dir / "app.json"
    if not app_json.is_file():
        log_warning(f"react-native-expo: no {type_path}/app.json — skipping")
        return
    if set_json_version(app_json, ["expo", "version"], new_version):
        log_success(f"Updated: {app_json.as_posix()}")


# ── Version formats ──────────────────────────────────────────────────────────
# The registry names a format per type (version.format); each format knows its file, how to read it and how to write it.
# Adding a type with an existing format needs no change here; a new format = one handler below.
def _resolve_gradle(p: str) -> str:
    # Also read projects that only have Kotlin DSL (build.gradle.kts)
    if not Path(f"{p}/build.gradle").is_file() and Path(f"{p}/build.gradle.kts").is_file():
        return f"{p}/build.gradle.kts"
    return f"{p}/build.gradle"


def _resolve_rn_native(p: str) -> str:
    ios_dir = Path(p) / "ios"
    if ios_dir.is_dir():
        plists = find_info_plists(ios_dir)
        if plists:
            return str(plists[0])
    return f"{p}/android/app/build.gradle"


def _read_gradle(vf: Path) -> str:
    m = re.search(r"^\s*version\s*=\s*['\"](\d+\.\d+\.\d+)['\"]", read_text(vf), re.MULTILINE)
    return m.group(1) if m else ""


def _read_pubspec(vf: Path) -> str:
    m = re.search(r"^version:\s*(\S+)", read_text(vf), re.MULTILINE)
    return (m.group(1) if m else "").split("+")[0].strip('"').strip("'")


def _read_package_json(vf: Path) -> str:
    return str(read_json(vf).get("version", "") or "")


def _read_rn_native(vf: Path) -> str:
    if vf.name.endswith("Info.plist"):
        m = re.search(r"CFBundleShortVersionString</key>\s*<string>([^<]*)</string>", read_text(vf))
        v = m.group(1) if m else ""
        if v.startswith("$("):  # an Xcode variable (MARKETING_VERSION) is not a readable version
            log_warning(f"The version in {vf.as_posix()} is an Xcode variable ({v}) and cannot be read — using the version.yml value")
            return ""
        return v
    m = re.search(r'versionName\s*"([^"]+)"', read_text(vf))
    return m.group(1) if m else ""


def _read_expo_app_json(vf: Path) -> str:
    return str((read_json(vf).get("expo") or {}).get("version", "") or "")


def _read_pyproject(vf: Path) -> str:
    return toml_get_version(read_text(vf))


def _read_cargo(vf: Path) -> str:
    target = _cargo_version_target(vf)
    if target is None:
        log_warning(f"No version key in {vf.as_posix()} — using the version.yml value")
        return ""
    holder, table = target
    info = _cargo_scan(holder)
    value = _TOML_VERSION_RE.match(split_eol(info["pieces"][info[table]])[0]).group(2)[1:-1]
    return value if VERSION_RE.match(value) else ""


class VersionFormat:
    """One version file format: resolve_file(type path) > file, read_version(file) > version, sync(...) writes it.

    list_files(type path) > every file sync writes; only needed when that is more than resolve_file
    """

    def __init__(self, resolve_file, read_version, sync, is_json=False, list_files=None):
        self.list_files = list_files or (lambda p: [Path(resolve_file(p))])
        self.resolve_file = resolve_file
        self.read_version = read_version
        self.sync = sync
        # JSON files are parsed before any write
        self.is_json = is_json


VERSION_FORMAT_HANDLERS = {
    "gradle": VersionFormat(_resolve_gradle, _read_gradle, _sync_spring, list_files=lambda p: _gradle_files(Path(p))),
    "pubspec": VersionFormat(lambda p: f"{p}/pubspec.yaml", _read_pubspec, _sync_flutter),
    "package_json": VersionFormat(lambda p: f"{p}/package.json", _read_package_json, _sync_package_json, is_json=True),
    "pyproject": VersionFormat(lambda p: f"{p}/pyproject.toml", _read_pyproject, _sync_python),
    "cargo": VersionFormat(lambda p: f"{p}/Cargo.toml", _read_cargo, _sync_cargo),
    "rn_native": VersionFormat(_resolve_rn_native, _read_rn_native, _sync_react_native,
                               list_files=lambda p: _rn_native_files(Path(p))),
    "expo_app_json": VersionFormat(lambda p: f"{p}/app.json", _read_expo_app_json, _sync_expo, is_json=True),
}


def version_format_handler(type_id: str):
    """Type id > VersionFormat, or None for types without a version file (basic) and unknown ids"""
    entry = project_type_by_id(type_id)
    format_name = (entry or {}).get("version", {}).get("format")
    if not format_name:
        return None
    handler = VERSION_FORMAT_HANDLERS.get(format_name)
    if handler is None:
        raise VersionError(f"[version] unknown version format '{format_name}' for type '{type_id}'")
    return handler


def sync_for_type(t: str, new_version: str):
    p = get_type_path(t)
    log_info(f"Sync by type: {t} → {new_version} (path: {p})")
    if project_type_by_id(t) is None:
        log_warning(f"Unknown type: {t} — skipping")
        return
    handler = version_format_handler(t)
    if handler is None:
        return  # basic: version.yml only
    handler.sync(t, Path(p), p, new_version)

def sync_all_project_files(cfg: Config, new_version: str):
    if cfg.types:
        log_info(f"Starting multi-type sync: {','.join(cfg.types)}")
        for t in cfg.types:
            sync_for_type(t, new_version)
    else:
        # No array -> treated as basic (Config already has primary=basic) — no target files
        sync_for_type(cfg.primary, new_version)


def highest_written_version(cfg: Config, floor: str):
    """(version, file) of the highest x.y.z above floor among all files a sync writes; (floor, None) without one"""
    highest, source = floor, None
    for t in (cfg.types or [cfg.primary]):
        handler = version_format_handler(t)
        if not handler:
            continue
        for vf in handler.list_files(get_type_path(t)):
            if not vf.is_file():
                continue
            try:
                found = handler.read_version(vf)
            except (OSError, ValueError, VersionError) as e:
                log_warning(f"Failed to read project file ({vf}): {e}")
                continue
            if VERSION_RE.match(found or "") and higher_version(highest, found) != highest:
                highest, source = found, vf
    return highest, source


def _values_to_replace(handler: VersionFormat, f: Path) -> list:
    """Every version value in the file that a sync would overwrite"""
    if handler.is_json:
        obj = read_json(f)
        if handler.sync is _sync_expo:
            obj = obj.get("expo") or {}
        return [str(obj.get("version") or "")]
    text = read_text(f)
    if handler.sync is _sync_spring:
        return re.findall(r"""^[ \t]*version[ \t]*=[ \t]*["']([^"'\r\n]*)["']""", text, re.MULTILINE)
    if handler.sync is _sync_flutter:
        return re.findall(r"""^version:[ \t]*["']?([^\s#"']+)""", text, re.MULTILINE)[:1]
    if handler.sync is _sync_python:
        pieces = split_lines(text)
        return [_TOML_VERSION_RE.match(split_eol(pieces[i])[0]).group(2)[1:-1] for i in _toml_version_lines(pieces)]
    if handler.sync is _sync_cargo:
        target = _cargo_version_target(f)
        if target is None:
            return []
        info = _cargo_scan(target[0])
        return [_TOML_VERSION_RE.match(split_eol(info["pieces"][info[target[1]]])[0]).group(2)[1:-1]]
    if f.name.endswith("Info.plist"):
        return [m.group(2) for m in _PLIST_VERSION_RE.finditer(text)]
    return re.findall(r'versionName "([^"]*)"', text)


def refuse_lowering(cfg: Config, new_version: str):
    """Stop before any write when a file holds a higher x.y.z than new_version, whatever suffix or v it carries.

    Keeping such a file instead would build and publish its version under the release's number.
    """
    wanted = tuple(map(int, new_version.split(".")))
    higher = []
    for t in (cfg.types or [cfg.primary]):
        handler = version_format_handler(t)
        if not handler:
            continue
        for f in handler.list_files(get_type_path(t)):
            if not f.is_file():
                continue
            for value in _values_to_replace(handler, f):
                found = re.match(r"\s*[vV]?(\d+)\.(\d+)\.(\d+)", value)
                if found and tuple(map(int, found.groups())) > wanted:
                    higher.append(f"{f.as_posix()} holds {value}, higher than {new_version}")
    if higher:
        raise VersionError(f"{'; '.join(higher)}. Nothing was changed: lower the version in the file, "
                           "or raise version.yml to it, and run again.")


# ── version.yml update (.sh update_version_yml equivalent) ───────────────────
def update_version_yml(cfg: Config, new_version: str):
    from datetime import datetime, timezone

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    user = os.environ.get("GITHUB_ACTOR") or os.environ.get("USER") or os.environ.get("USERNAME") or "unknown"

    if get_yml_version() == new_version:
        # Same version already: leave the file untouched, timestamp included (idempotent)
        log_info(f"version.yml is already {new_version} — no change")
        cfg.current_version = new_version
        return
    log_debug(f"Updating version.yml: {new_version}")
    # Replace the whole value whatever its quotes, v prefix or prerelease suffix; keep only the end-of-line comment.
    replaced = set_yml_field(
        r"^version:[ \t]*(?:\"[^\"]*\"|'[^']*'|[^#\s]*)([ \t]*#.*)?[ \t]*$",
        lambda m: f'version: "{new_version}"' + (m.group(1) or ""),
    )
    if not replaced:
        # Emitting a success log and the new version would release the new number while version.yml stays unchanged
        raise VersionError("Could not update the version line in version.yml. Fix it to the `version: \"x.y.z\"` form and run again.")
    # metadata fields are updated only when present (.sh yq -e guard equivalent)
    set_yml_field(r"^(\s+last_updated:\s*).*$", lambda m: f'{m.group(1)}"{timestamp}"')
    set_yml_field(r"^(\s+last_updated_by:\s*).*$", lambda m: f'{m.group(1)}"{user}"')

    cfg.current_version = new_version
    log_success(f"version.yml updated: {new_version}")


# ── sync (.sh sync_versions equivalent) ────────────────────────────────────
def sync_versions(cfg: Config, bump: str | None = None) -> str:
    preflight_version_files(cfg)
    yml_version = cfg.current_version
    project_version = get_project_file_version(cfg)

    log_info("Checking version sync")
    log_info(f"  version.yml: {yml_version}")
    log_info(f"  Project file: {project_version}")

    # A sync writes one version into every project file, so none of them may be higher than it
    highest, source = yml_version, None
    if VERSION_RE.match(yml_version):
        highest, source = highest_written_version(cfg, yml_version)
        # Judged against the number that ends up in the files: the next release when a bump follows
        target = higher_version(highest, project_version) if VERSION_RE.match(project_version) else highest
        refuse_lowering(cfg, increment_version(target, bump) if bump else target)

    if yml_version != project_version or source:
        if VERSION_RE.match(yml_version) and (VERSION_RE.match(project_version) or source):
            higher = higher_version(highest, project_version) if VERSION_RE.match(project_version) else highest
            if source and higher == highest:
                log_info(f"Highest version is in {source.as_posix()}")
            log_info(f"Version mismatch detected, syncing to the higher version: {higher}")
            if higher != yml_version:
                update_version_yml(cfg, higher)
            if higher != project_version:
                sync_all_project_files(cfg, higher)
            return higher
        log_warning("Cannot sync because of a version format error")
        return yml_version

    # primary matches — for multi-type, align the non-primary files
    if cfg.types:
        log_info(f"Multi-type — aligning every type's files to the version.yml version: {yml_version}")
        sync_all_project_files(cfg, yml_version)
    log_success(f"Versions already in sync: {yml_version}")
    return yml_version


def preflight_version_files(cfg: Config):
    """Read every version file before writing. Prevents stopping with only some files updated (#683)."""
    for t in (cfg.types or [cfg.primary]):
        handler = version_format_handler(t)
        if not handler:
            continue
        for f in handler.list_files(get_type_path(t)):
            if f.is_file():
                (read_json if handler.is_json else read_text)(f)


def update_all_versions(cfg: Config, new_version: str):
    log_info(f"Updating all version files: {new_version}")
    preflight_version_files(cfg)
    refuse_lowering(cfg, new_version)
    update_version_yml(cfg, new_version)
    sync_all_project_files(cfg, new_version)
    log_success(f"All version files updated: {new_version}")


USAGE = """Usage: version_manager.py {get|get-code|get-option|get-types|increment|increment-code|set|sync|validate} [version]

Commands:
  get            - Get the current version (with sync)
  get-code       - Get the current VERSION_CODE
  increment      - Bump the version + bump VERSION_CODE
                   [--bump major|minor|patch] (default patch — previous behavior when omitted)
  increment-code - Bump VERSION_CODE only
  set            - Set a specific version
  sync           - Sync version files
  validate       - Validate the version format
"""


def _strip_yaml_comment(line: str) -> str:
    """Treat text after ` #` outside quotes as a comment and remove it. A # inside quotes (URL fragments, etc.) stays."""
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
    return line


def get_option(key: str):
    """Return the scalar value of metadata.template.options.<key>. None if missing.

    key accepts a dotted path (e.g. changelog.provider -> provider of the changelog block under options).
    Workflows that read version.yml directly with grep/regex silently get wrong values depending on indent,
    quotes, comments and nested keys with the same name. Follows open blocks on a stack and reads only
    the direct keys of exactly that path (#832, #851).
    """
    parts = key.split(".")
    prefix, leaf = ["metadata", "template", "options"] + parts[:-1], parts[-1]
    stack = []  # [(block name, indent)] — the blocks enclosing the current line
    for raw in yml_lines():
        line = _strip_yaml_comment(raw).rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        # Same or shallower indent means we left that block
        while stack and indent <= stack[-1][1]:
            stack.pop()
        m = re.match(r"^([A-Za-z0-9_]+):\s*(.*)$", line.strip())
        if not m:
            continue
        name, rest = m.group(1), m.group(2)
        if rest == "" or rest[:1] in "|>":
            # Child block or multi-line string — block the name so "a: b" inside a multi-line string is not read as a key
            stack.append((name if rest == "" else "\0scalar", indent))
            continue
        if name == leaf and [n for n, _ in stack] == prefix:
            return _unquote(rest)
    return None


def parse_bump_flag(argv) -> str | None:
    """Parse `increment --bump <level>`. No flag -> 'patch' (old behavior); invalid value -> None.

    Why not argparse: this CLI must keep its positional contract (`set 1.2.3`, etc.),
    and the .sh shim passes arguments through, so parsing stays simple.
    """
    if "--bump" not in argv:
        return "patch"
    idx = argv.index("--bump")
    if idx + 1 >= len(argv):
        return None
    value = argv[idx + 1]
    return value if value in ("major", "minor", "patch") else None


def main(argv):
    try:
        return _main(argv)
    except VersionError as e:
        log_error(str(e))
        return 1


def _main(argv):
    command = argv[1] if len(argv) > 1 else "get"

    if command not in ("get", "get-code", "get-option", "get-types", "increment", "increment-code", "set", "sync", "validate"):
        print(USAGE, file=sys.stderr)
        return 1

    # version_code-only commands must work without a version key (existing contract)
    # validate can check a version given as an argument without a version value in version.yml
    needs_yml_version = command not in ("get-code", "increment-code", "get-option", "get-types") and not (command == "validate" and len(argv) > 2)
    cfg = Config(require_version=needs_yml_version)

    if command == "get-option":
        # get-option KEY [DEFAULT] — print DEFAULT (or an empty string) when the key is missing
        if len(argv) < 3:
            log_error("Specify a key: version_manager.py get-option semver_auto [default]")
            return 1
        value = get_option(argv[2])
        print(value if value is not None else (argv[3] if len(argv) > 3 else ""))
        return 0
    if command == "get-types":
        # Print project_types as csv — replaces workflows grepping only one-line arrays and missing block lists
        print(",".join(parse_project_types()))
        return 0
    if command == "get":
        version = sync_versions(cfg)
        log_success(f"Current version: {version}")
        print(version)
    elif command == "get-code":
        code = get_version_code()
        log_success(f"Current VERSION_CODE: {code}")
        print(code)
    elif command == "increment-code":
        new_code = increment_version_code()
        sync_build_number(cfg, new_code)
        print(new_code)
    elif command == "increment":
        bump = parse_bump_flag(argv)
        if bump is None:
            log_error("--bump must be one of major|minor|patch")
            return 1
        log_info("Checking version sync")
        current = sync_versions(cfg, bump)
        if not validate_version(current):
            return 1
        new_version = increment_version(current, bump)
        log_info(f"Version update ({bump}): {current} → {new_version}")
        update_all_versions(cfg, new_version)
        sync_build_number(cfg, increment_version_code())
        log_success(f"Version updated: {new_version}")
        print(new_version)
    elif command == "set":
        new_version = argv[2] if len(argv) > 2 else ""
        if not new_version:
            log_error("Specify the new version: version_manager.py set 1.2.3")
            return 1
        if not validate_version(new_version):
            return 1
        log_info(f"Setting version: {new_version}")
        update_all_versions(cfg, new_version)
        sync_build_number(cfg, get_version_code())  # set does not bump the code but aligns files with the current value
        log_success(f"Version set: {new_version}")
        print(new_version)
    elif command == "sync":
        synced = sync_versions(cfg)
        log_success(f"Versions synced: {synced}")
        print(synced)
    elif command == "validate":
        version = argv[2] if len(argv) > 2 else cfg.current_version
        if not version:
            version = get_project_file_version(cfg)
        if validate_version(version):
            log_success(f"Valid version format: {version}")
            print(version)
            return 0
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    sys.exit(main(sys.argv))
