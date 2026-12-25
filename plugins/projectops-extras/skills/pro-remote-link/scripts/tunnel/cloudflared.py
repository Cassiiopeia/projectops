"""cloudflared binary: find an installed one > install the official release binary (sha256 checked) into the state folder > read rate limits from its log
The managed copy needs no admin rights or package manager, so an unattended session can install it (winget waits on UAC)
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from . import state

IS_WINDOWS = sys.platform.startswith("win")
EXECUTABLE_NAME = "cloudflared.exe" if IS_WINDOWS else "cloudflared"
# Managed copy installed by this skill
MANAGED_DIR = state.STATE_DIR / "bin"
MANAGED_PATH = MANAGED_DIR / EXECUTABLE_NAME
# Latest official release: each asset has its download address and published sha256
RELEASE_API_URL = "https://api.github.com/repos/cloudflare/cloudflared/releases/latest"
DOWNLOAD_TIMEOUT_SECONDS = 120
# Answer to "may the tunnel tool be downloaded?", kept in the shared state file (both skills read it)
CONSENT_KEY = "cloudflared_install_consent"
CONSENT_ANSWERS = ("yes", "no")
# Quick tunnel refused because too many were asked for in a short time (cleared after a few minutes)
RATE_LIMIT_PATTERN = re.compile(r"status(?:_code)?[\s=:\"']*429\b|429 Too Many Requests", re.IGNORECASE)


def _installed_candidates() -> list[Path]:
    """Places installers put cloudflared when it is not on PATH (winget link, MSI install folder)"""
    if not IS_WINDOWS:
        return [Path("/opt/homebrew/bin/cloudflared"), Path("/usr/local/bin/cloudflared")]
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    roots = [os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")]
    return [local / "Microsoft" / "WinGet" / "Links" / EXECUTABLE_NAME,
            *(Path(root) / "cloudflared" / EXECUTABLE_NAME for root in roots if root)]


def find() -> str | None:
    """cloudflared path: PATH > the managed copy > known install folders"""
    on_path = shutil.which("cloudflared")
    if on_path:
        return on_path
    for candidate in (MANAGED_PATH, *_installed_candidates()):
        if candidate.is_file():
            return str(candidate)
    return None


def _asset_name() -> str | None:
    """Release asset for this OS and CPU. Windows on ARM runs the amd64 build"""
    machine = platform.machine().lower()
    is_arm64 = machine in ("arm64", "aarch64")
    is_64bit = machine in ("amd64", "x86_64") or is_arm64
    if IS_WINDOWS:
        return "cloudflared-windows-amd64.exe" if is_64bit else "cloudflared-windows-386.exe"
    if sys.platform == "darwin":
        return "cloudflared-darwin-arm64.tgz" if is_arm64 else "cloudflared-darwin-amd64.tgz"
    if sys.platform.startswith("linux"):
        if is_arm64:
            return "cloudflared-linux-arm64"
        if machine.startswith("arm"):
            return "cloudflared-linux-arm"
        return "cloudflared-linux-amd64" if is_64bit else "cloudflared-linux-386"
    return None


def _version(binary: Path) -> str | None:
    try:
        completed = subprocess.run([str(binary), "--version"], capture_output=True, stdin=subprocess.DEVNULL,
                                   timeout=30, encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    output = (completed.stdout or "") + (completed.stderr or "")
    return output.strip() if completed.returncode == 0 and "cloudflared" in output.lower() else None


def _extract_tgz(archive: Path, target: Path) -> None:
    with tarfile.open(archive, "r:gz") as bundle:
        member = next((item for item in bundle.getmembers()
                       if item.isfile() and Path(item.name).name == "cloudflared"), None)
        if member is None:
            raise ValueError("no cloudflared inside the archive")
        source = bundle.extractfile(member)
        with open(target, "wb") as handle:
            shutil.copyfileobj(source, handle)


def _open_url(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": "remote-link-cli"})
    return urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_SECONDS)


def _release_asset(name: str) -> tuple[str, str]:
    """(download address, published sha256) of one release asset; ValueError when either is missing"""
    with _open_url(RELEASE_API_URL) as response:
        assets = json.load(response).get("assets") or []
    for asset in assets:
        algorithm, _, expected = str(asset.get("digest") or "").partition(":")
        if asset.get("name") == name and algorithm == "sha256" and expected:
            return str(asset["browser_download_url"]), expected.lower()
    raise ValueError(f"no published sha256 for {name}; not installed")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def install() -> tuple[str | None, str | None]:
    """Download the release binary into the managed folder. (path, None) on success, (None, reason) on failure.
    Writes to a temporary file first, so a failed download leaves nothing behind"""
    asset = _asset_name()
    if asset is None:
        return None, f"no cloudflared release for {sys.platform} {platform.machine()}"
    MANAGED_DIR.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix="cloudflared-", dir=MANAGED_DIR)
    os.close(descriptor)
    download = Path(temporary_name)
    binary = download.with_name(download.name + "-bin")
    try:
        url, expected = _release_asset(asset)
        with _open_url(url) as response, open(download, "wb") as handle:
            shutil.copyfileobj(response, handle)
        # Nothing is unpacked or run before the file matches the published sha256
        if _sha256(download) != expected:
            return None, f"sha256 of {asset} does not match the release; not installed"
        if asset.endswith(".tgz"):
            _extract_tgz(download, binary)
        else:
            os.replace(download, binary)
        if not IS_WINDOWS:
            os.chmod(binary, 0o755)
        if _version(binary) is None:
            return None, f"downloaded {asset} does not run"
        os.replace(binary, MANAGED_PATH)
        return str(MANAGED_PATH), None
    except (OSError, urllib.error.URLError, ValueError, tarfile.TarError) as error:
        return None, f"{type(error).__name__}: {error}"
    finally:
        for leftover in (download, binary):
            try:
                leftover.unlink()
            except OSError:
                pass


def consent() -> str | None:
    """Remembered answer: "yes", "no" or None (never asked)"""
    answer = state.load().get(CONSENT_KEY)
    return answer if answer in CONSENT_ANSWERS else None


def _consent_question() -> str:
    return ("Ask the user before anything is downloaded. What: cloudflared, Cloudflare's free tunnel tool. "
            "Why: it makes the address that opens from outside this computer (traffic passes through Cloudflare; "
            f"no Cloudflare account). Where: the official GitHub release, saved to {MANAGED_PATH} "
            "(no admin rights, not installed system-wide)")


def ensure(answer: str | None = None) -> dict:
    """cloudflared ready to run, downloading it only with a yes. A new answer is remembered.
    {"binary", "installed"} on success; {"ok": False, "code", "summary", "next"} otherwise"""
    if answer in CONSENT_ANSWERS:
        state.remember_value(CONSENT_KEY, answer)
    binary = find()
    if binary:
        return {"binary": binary, "installed": None}
    remembered = answer or consent()
    if remembered is None:
        return {"ok": False, "code": "install_needs_consent", "summary": "cloudflared is missing; nothing was downloaded",
                "ask_user": _consent_question(),
                "next": "run again with --install yes (the user agreed) or --install no (the user declined)"}
    if remembered == "no":
        return {"ok": False, "code": "install_declined",
                "summary": "the user declined installing cloudflared; nothing was downloaded",
                "next": "do not ask again; use --install yes only if the user now asks for the outside address"}
    binary, reason = install()
    if not binary:
        return {"ok": False, "code": "tool_missing",
                "summary": f"cloudflared is not installed and the download failed ({reason})",
                "next": ("install it by hand, then run again: put the release binary from "
                         "https://github.com/cloudflare/cloudflared/releases on PATH (no admin rights needed), "
                         "or macOS `brew install cloudflared`, Windows `winget install Cloudflare.cloudflared` "
                         "(winget waits on an admin prompt, so only with the user at the screen)")}
    return {"binary": binary, "installed": binary}


def is_rate_limited(log_path: Path) -> bool:
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return RATE_LIMIT_PATTERN.search(text) is not None
