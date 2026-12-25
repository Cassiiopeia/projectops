#!/usr/bin/env python3
"""Keeps an app with wrong settings out of the store (stdlib + curl + git).

  merge <env file>                      add .github/config/public.env to the secret .env
  check-urls <env file>                 every address opens (certificate verified), health addresses answer 200
  verify-artifact <aab|ipa> <env file>  the built app carries the same addresses, no blocked domain, and (IPA) the
                                        usage descriptions its Flutter plugins need (pubspec.lock in $APP_ROOT)
  check-issues                          the build holds every development-branch commit of its issues
  split <local .env>                    move non-secret values into public.env (prints key names only)
  superseded <branch>                   the branch already carries a newer version than this checkout: the run builds nothing

A repository that configures nothing only fails when an address does not open or the built .env differs.
Optional .github/config/store-guard.json:
  {"health_urls": [], "blocked_domains": [], "skip_hosts": [], "require_issue_commits": false,
   "address_sources": [], "required_pages": [], "has_server": true, "usage_descriptions": {}}
address_sources: code files (from the repository root) whose http(s) literals are called before the build and looked
for in the built app, for addresses written in code.
required_pages: [{"file": "lib/links.dart", "constant": "apiBaseUrl", "path": "/health"}] - the constant's address, with
the optional path, must answer 200 (redirects followed); a constant missing from the file fails. has_server false: checking no address is expected.
usage_descriptions: {"plugin": ["NS...UsageDescription"]} adds a plugin or replaces its keys; [] turns a plugin off.
Values are never printed: key names and host names only, and neither on the success lines of a public repository.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
import plistlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import version_bump_wait
from apply_build_profile import parse_env_line

DEFAULT_PUBLIC = Path(".github/config/public.env")
DEFAULT_CONFIG = Path(".github/config/store-guard.json")
ADDRESS_SCHEMES = ("http", "https", "ws", "wss")
SECRET_KEY_WORDS = ("TOKEN", "SECRET", "PASSWORD", "PRIVATE", "CREDENTIAL", "KEY", "DSN", "WEBHOOK")
SWITCH_VALUES = ("true", "false")
PROBE_TIMEOUT_SECONDS = 15
PROBE_RETRIES = 2
URL_LITERAL = re.compile(r"(?:https?|wss?)://[^\s\"'`<>)\\]+")
COMMENT_STARTS = ("//", "#", "*", "/*", "<!--")
ISSUE_URL = re.compile(r"github\.com/[\w.-]+/[\w.-]+/issues/(\d+)")
# Flutter plugin > Info.plist keys App Store Connect rejects the upload without (ITMS-90683).
# Only plugins that always touch the protected API: a wrong entry here blocks a good release.
PLUGIN_USAGE_KEYS = {
    "camera": ["NSCameraUsageDescription"],
    "flutter_contacts": ["NSContactsUsageDescription"],
    "geolocator": ["NSLocationWhenInUseUsageDescription"],
    "image_picker": ["NSPhotoLibraryUsageDescription"],
    "mobile_scanner": ["NSCameraUsageDescription"],
    "photo_manager": ["NSPhotoLibraryUsageDescription"],
    "record": ["NSMicrophoneUsageDescription"],
    "speech_to_text": ["NSMicrophoneUsageDescription", "NSSpeechRecognitionUsageDescription"],
}
APP_INFO_PLIST = re.compile(r"Payload/[^/]+\.app/Info\.plist")


def fail(message: str):
    print(f"::error::{message}", file=sys.stderr)
    sys.exit(1)


def warn(message: str):
    print(f"::warning::{message}", file=sys.stderr)


def say(message: str):
    print(message, file=sys.stderr)


# Public run logs

def is_public_log() -> bool:
    """A GitHub Actions run of a repository not known to be private: its log is readable by anyone"""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return False
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        return event["repository"]["private"] is not True
    except (KeyError, TypeError, OSError, ValueError):
        return True


# Files

def read_env(text: str) -> dict:
    """key > value, the last declaration wins (dotenv behavior)"""
    return dict(parsed for parsed in map(parse_env_line, text.splitlines()) if parsed)


def read_env_file(path: Path) -> dict:
    return read_env(path.read_text(encoding="utf-8", errors="surrogateescape")) if path.is_file() else {}


def read_config(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        fail(f"Cannot read {path}: {error}")
    if not isinstance(data, dict):
        fail(f"{path} is not a JSON object")
    return data


def address_of(value: str):
    """The parsed address when the value is a web address, else None"""
    parts = urlsplit(value.strip())
    return parts if parts.scheme.lower() in ADDRESS_SCHEMES and parts.hostname else None


def source_urls(config_path: Path, config: dict) -> list[tuple]:
    """(file, parsed address) of every literal in the address_sources; a host built from a variable is left out"""
    root = config_path.resolve().parents[2]
    found = []
    for name in config.get("address_sources") or []:
        path = root / name
        if not path.is_file():
            fail(f"address_sources names {name}, which does not exist")
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lstrip().startswith(COMMENT_STARTS):
                continue
            for literal in URL_LITERAL.findall(line):
                parts = address_of(literal)
                if parts and not set("${}") & set(parts.netloc):
                    found.append((name, parts))
    return found


def required_page_urls(config_path: Path, config: dict) -> list[tuple]:
    """(label, address) of every required_pages entry: the literal the constant is set to, plus its path"""
    root = config_path.resolve().parents[2]
    pages = []
    for entry in config.get("required_pages") or []:
        name, constant = entry.get("file"), entry.get("constant")
        path = root / str(name)
        if not name or not constant or not path.is_file():
            fail(f"required_pages needs an existing file and a constant: {name}, {constant}")
        match = re.search(rf"(?<![\w$]){re.escape(constant)}\s*[:=]\s*[\"'`]([^\"'`]*)[\"'`]",
                          path.read_text(encoding="utf-8", errors="replace"))
        if not match:
            fail(f"required_pages: {constant} is not set to a text in {name}")
        if not address_of(match.group(1)) or "$" in match.group(1):
            fail(f"required_pages: {constant} in {name} is not a plain web address")
        suffix = entry.get("path") or ""
        url = match.group(1).rstrip("/") + "/" + suffix.lstrip("/") if suffix else match.group(1)
        pages.append((f"{constant}{' ' + suffix if suffix else ''}", url))
    return pages


# merge

def merge(env_file: Path, public_file: Path) -> None:
    public = read_env_file(public_file)
    if not public:
        say(f"No {public_file}: the secret .env is used as it is")
        return
    if not env_file.is_file():
        env_file.write_text("", encoding="utf-8")
    text = env_file.read_text(encoding="utf-8", errors="surrogateescape")
    secret = read_env(text)
    different = sorted(key for key in public if key in secret and secret[key] != public[key])
    if different:
        fail(f"These keys differ between the secret .env and {public_file}: {', '.join(different)}. "
             "The repository file is the source: remove them from the secret")
    added = [f"{key}={value}" for key, value in public.items() if key not in secret]
    if added:
        separator = "" if not text or text.endswith("\n") else "\n"
        env_file.write_text(text + separator + "\n".join(added) + "\n", encoding="utf-8", errors="surrogateescape")
    say(f"Merged {public_file}: {len(public)} key(s)")


# check-urls

def is_local_host(host: str) -> bool:
    """A loopback or private-network host: the build machine cannot tell whether a phone reaches it"""
    if host == "localhost" or host.endswith(".local"):
        return True
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return False

def probe(url: str, should_follow_redirects: bool = False) -> tuple:
    """(HTTP status or 0 when it did not open, curl's reason); certificates are verified"""
    done = subprocess.run(["curl", "-sS", *(["-L"] if should_follow_redirects else []), "-o", os.devnull, "-w", "%{http_code}", "--max-time", str(PROBE_TIMEOUT_SECONDS),
                           "--retry", str(PROBE_RETRIES), "--retry-connrefused", url],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    status = int(done.stdout[-3:]) if done.stdout[-3:].isdigit() else 0
    if done.returncode == 0:
        return status, ""
    reason = next((line for line in done.stderr.splitlines() if line.startswith("curl:")), f"curl exit {done.returncode}")
    # curl's message can quote the address: keep the text, drop anything that looks like one
    return 0, re.sub(r"\w+://\S+", "<address>", reason)


def check_urls(env_file: Path, config: dict, sources: list, pages: list) -> None:
    values = read_env_file(env_file)
    blocked = [domain.lower() for domain in config.get("blocked_domains") or []]
    skipped = {host.lower() for host in config.get("skip_hosts") or []}
    problems, origins = [], {}
    is_hidden = is_public_log()
    settings = [(key, value, address_of(value)) for key, value in values.items()]
    settings += [(name, parts.geturl(), parts) for name, parts in sources]
    for key, value, parts in settings:
        for domain in blocked:
            if domain in value.lower():
                problems.append(f"{key}: holds the blocked domain {domain}")
        if parts and is_local_host(parts.hostname):
            warn(f"{key} points to a local or private address ({parts.hostname}): a released app cannot reach it")
        elif parts and parts.hostname not in skipped:
            # Only the origin is called: a webhook or action address is never triggered
            scheme = {"ws": "http", "wss": "https"}.get(parts.scheme.lower(), parts.scheme.lower())
            port = f":{parts.port}" if parts.port else ""
            keys = origins.setdefault(f"{scheme}://{parts.hostname}{port}/", [])
            if key not in keys:
                keys.append(key)
    for origin, keys in origins.items():
        status, reason = probe(origin)
        host = urlsplit(origin).hostname
        if status:
            say(f"  opens: HTTP {status}" if is_hidden else f"  opens: {', '.join(keys)} ({host}, HTTP {status})")
        else:
            problems.append(f"{', '.join(keys)}: {host} does not open ({reason})")
    for url in config.get("health_urls") or []:
        status, reason = probe(url)
        if status != 200:
            problems.append(f"health address on {urlsplit(url).hostname} answered {status or reason}, not 200")
        else:
            say("  healthy: HTTP 200" if is_hidden else f"  healthy: {urlsplit(url).hostname}")
    for label, url in pages:
        host = urlsplit(url).hostname
        status, reason = probe(url, should_follow_redirects=True)
        problems += [f"{label}: holds the blocked domain {domain}" for domain in blocked if domain in url.lower()]
        if status != 200:
            problems.append(f"{label}: the page on {host} answered {status or reason}, not 200")
        else:
            say("  page answers 200" if is_hidden else f"  answers 200: {label} ({host})")
    if problems:
        for problem in problems:
            print(f"::error::{problem}", file=sys.stderr)
        fail(f"{len(problems)} address problem(s): the store build stops here. A host that only refuses the build "
             f"machine goes into skip_hosts of {DEFAULT_CONFIG}")
    checked = len(origins) + len(config.get("health_urls") or []) + len(pages)
    if checked:
        say(f"Checked {checked} address(es)")
    elif config.get("has_server", True):
        warn("No address was checked: the settings hold none. For an address written in code, name its file in "
             f"address_sources of {DEFAULT_CONFIG}; for an app without a server, set has_server to false")
    else:
        say("No address to check: has_server is false")


# verify-artifact

def locked_packages(lock_file: Path) -> set[str]:
    """Package names of a pubspec.lock; empty when there is none (not a Flutter app)"""
    if not lock_file.is_file():
        return set()
    return set(re.findall(r"^  ([a-z0-9_]+):\s*$", lock_file.read_text(encoding="utf-8", errors="replace"), re.M))


def missing_usage_keys(archive: zipfile.ZipFile, packages: set[str], config: dict) -> list[str]:
    """One problem line per usage description that a used plugin needs and the app's Info.plist does not fill in"""
    wanted = {**PLUGIN_USAGE_KEYS, **(config.get("usage_descriptions") or {})}
    needed: dict = {}
    for plugin in sorted(packages & set(wanted)):
        for key in wanted[plugin]:
            needed.setdefault(key, []).append(plugin)
    name = next((n for n in archive.namelist() if APP_INFO_PLIST.fullmatch(n)), None)
    if not needed or not name:
        return []
    info = plistlib.loads(archive.read(name))
    say(f"Checked {len(needed)} usage description(s) needed by the plugins")
    return [f"Info.plist has no {key}, needed by {', '.join(plugins)}: App Store Connect rejects the upload"
            for key, plugins in needed.items() if not str(info.get(key) or "").strip()]


def verify_artifact(artifact: Path, env_file: Path, public_file: Path, config: dict, sources: list) -> None:
    # .env wins: it is already merged, and a build profile may have changed a switch after the merge
    expected = {**read_env_file(public_file), **read_env_file(env_file)}
    blocked = [domain.lower().encode() for domain in config.get("blocked_domains") or []]
    problems, packed, seen = [], None, set()
    wanted = {value.encode() for key, value in expected.items() if key.startswith("EXPO_PUBLIC_") and address_of(value)}
    hosts = {parts.hostname.encode() for _, parts in sources if not is_local_host(parts.hostname)}
    with zipfile.ZipFile(artifact) as archive:
        for name in archive.namelist():
            data = archive.read(name)
            if name.endswith("flutter_assets/" + env_file.name):
                packed = read_env(data.decode("utf-8", errors="surrogateescape"))
            lowered = data.lower() if blocked else b""
            problems += [f"{name}: holds the blocked domain {domain.decode()}" for domain in blocked if domain in lowered]
            seen |= {value for value in wanted | hosts if value in data}
        if artifact.suffix.lower() == ".ipa":
            lock_file = Path(os.environ.get("APP_ROOT") or ".") / "pubspec.lock"
            problems += missing_usage_keys(archive, locked_packages(lock_file), config)
    if packed is not None:
        different = sorted(key for key, value in expected.items()
                           if (address_of(value) or address_of(packed.get(key, ""))) and packed.get(key) != value)
        if different:
            problems.append(f"the .env inside the app differs from the build settings: {', '.join(different)}")
        say("Compared the .env inside the app")
    else:
        # Compiled into the code: a value the app never reads is not there, so this only warns
        for key, value in expected.items():
            if value.encode() in wanted - seen:
                warn(f"{key} is not found in the built app")
        say("Addresses are compiled into the app: blocked domains and EXPO_PUBLIC_ values checked")
    if hosts:
        # A constant the app never uses is dropped by the compiler: only none at all means the wrong code was built
        missing = sorted(host.decode() for host in hosts - seen)
        if len(missing) == len(hosts):
            problems.append(f"none of the addresses of address_sources is inside the app: {', '.join(missing)}")
        elif missing:
            warn(f"Not found in the built app: {', '.join(missing)}")
        say(f"Found {len(hosts) - len(missing)} of {len(hosts)} host(s) of address_sources inside the app")
    if problems:
        for problem in problems:
            print(f"::error::{problem}", file=sys.stderr)
        fail("The built app failed the checks: it is not submitted")


# check-issues

def git(*arguments: str):
    done = subprocess.run(["git", *arguments], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return done.stdout.strip() if done.returncode == 0 else None


def development_branch(version_yml: Path) -> str:
    """development_branch (old name deploy_branch), else the default branch of a trunk repository, else develop"""
    text = version_yml.read_text(encoding="utf-8", errors="replace") if version_yml.is_file() else ""
    for keys in ("development_branch|deploy_branch", "default_branch"):
        match = re.search(rf"^\s+(?:{keys}):\s*[\"']?([\w./-]+)", text, re.M)
        if match:
            return match.group(1)
    return "develop"


def check_issues(config: dict) -> None:
    branch = development_branch(Path(git("rev-parse", "--show-toplevel") or ".") / "version.yml")
    depth = ["--unshallow"] if git("rev-parse", "--is-shallow-repository") == "true" else []
    fetched = git("fetch", "-q", "--tags", *depth, "origin", branch)
    previous = git("describe", "--tags", "--abbrev=0", "HEAD^")
    if fetched is None or previous is None:
        warn(f"Issue commits not checked: no previous release tag or no '{branch}' branch")
        return
    shipped = set(ISSUE_URL.findall(git("log", "--format=%B", f"{previous}..HEAD") or ""))
    missing: dict = {}
    for line in (git("log", "--no-merges", "--format=%h%x09%s %b%x00", "HEAD..FETCH_HEAD") or "").split("\x00"):
        commit, _, message = line.strip().partition("\t")
        for number in set(ISSUE_URL.findall(message)) & shipped:
            missing.setdefault(number, []).append(commit)
    if not missing:
        say(f"Every '{branch}' commit of the {len(shipped)} issue(s) since {previous} is in this build")
        return
    listed = "; ".join(f"#{number}: {', '.join(commits)}" for number, commits in sorted(missing.items()))
    message = f"Commits of issues in this release are not in this build ({listed}): do not report them as released"
    if config.get("require_issue_commits"):
        fail(message)
    warn(message)


# split

def is_public(key: str, value: str) -> bool:
    """A web address without credentials, or an on/off switch, under a key that does not name a secret"""
    if any(word in key.upper() for word in SECRET_KEY_WORDS):
        return False
    parts = address_of(value)
    if parts:
        return not (parts.username or parts.password or parts.query)
    return value.lower() in SWITCH_VALUES


def split(local_env: Path, public_file: Path) -> None:
    values = read_env_file(local_env)
    if not values:
        fail(f"No values in {local_env}")
    moved = {key: value for key, value in values.items() if is_public(key, value)}
    public = {**read_env_file(public_file), **moved}
    public_file.parent.mkdir(parents=True, exist_ok=True)
    public_file.write_text("".join(f"{key}={value}\n" for key, value in public.items()), encoding="utf-8")
    rest = local_env.with_name(local_env.name + ".secret-only")
    with open(rest, "w", encoding="utf-8", opener=lambda path, flags: os.open(path, flags, 0o600)) as handle:
        handle.write("".join(f"{key}={value}\n" for key, value in values.items() if key not in moved))
    say(f"To {public_file} (commit it): {', '.join(moved) or 'nothing'}")
    say(f"Left secret in {rest} (do not commit; register it as ENV_FILE): {', '.join(k for k in values if k not in moved) or 'nothing'}")


def version_of(version_yml_text: str):
    """version.yml text > (major, minor, patch); None when it names none"""
    found = re.search(r'^version:\s*["\']?(\d+)\.(\d+)\.(\d+)', version_yml_text or "", re.MULTILINE)
    return tuple(int(part) for part in found.groups()) if found else None


def check_superseded(branch: str) -> None:
    """A run that waited while a newer version was released would build and upload an older one after it"""
    own = version_of(git("show", "HEAD:version.yml"))
    # A push run waits for the bump of its own commit first
    bump_run = version_bump_wait.wait_for_bump()
    is_fetched = git("fetch", "origin", branch) is not None
    newest = version_of(git("show", "FETCH_HEAD:version.yml")) if is_fetched else None
    # Unreadable on either side: build as asked, the store still refuses a used number
    is_superseded = bool(own and newest and newest > own)
    if is_superseded and bump_run and version_bump_wait.is_unbuilt_bump(branch, bump_run):
        is_superseded = False
    text = lambda version: ".".join(map(str, version)) if version else "unknown"
    if is_superseded:
        message = f"{branch} is at {text(newest)}: this run for {text(own)} is superseded and builds nothing (its own run builds {text(newest)})"
        print(f"::notice title=Superseded run::{message}")
    elif own and newest and newest > own:
        print(f"{branch} moved to {text(newest)} by this push's own bump only: building {text(own)} as started")
    else:
        print(f"Version {text(own)} is current on {branch} ({text(newest)})")
    for variable, line in (("GITHUB_OUTPUT", f"superseded={'true' if is_superseded else 'false'}"),
                           ("GITHUB_STEP_SUMMARY", f"Superseded run: {message}" if is_superseded else "")):
        if line and os.environ.get(variable):
            with open(os.environ[variable], "a", encoding="utf-8") as out:
                out.write(line + "\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Keep wrong app settings out of the store")
    parser.add_argument("command", choices=("merge", "check-urls", "verify-artifact", "check-issues", "split", "superseded"))
    parser.add_argument("paths", nargs="*", help="env file; for verify-artifact the app file first")
    parser.add_argument("--public", default=str(DEFAULT_PUBLIC))
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    args = parser.parse_args(argv)
    if args.command == "superseded":
        if len(args.paths) != 1:
            parser.error("superseded takes the branch name")
        check_superseded(args.paths[0])
        return 0
    needed = {"check-issues": 0, "verify-artifact": 2}.get(args.command, 1)
    if len(args.paths) != needed:
        parser.error(f"{args.command} takes {needed} path(s)")
    paths, public, config = [Path(p) for p in args.paths], Path(args.public), read_config(Path(args.config))
    sources = source_urls(Path(args.config), config)
    if args.command == "merge":
        merge(paths[0], public)
    elif args.command == "check-urls":
        check_urls(paths[0], config, sources, required_page_urls(Path(args.config), config))
    elif args.command == "verify-artifact":
        verify_artifact(paths[0], paths[1], public, config, sources)
    elif args.command == "check-issues":
        check_issues(config)
    else:
        split(paths[0], public)
    return 0


if __name__ == "__main__":
    sys.exit(main())
