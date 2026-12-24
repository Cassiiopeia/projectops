#!/usr/bin/env python3
"""Android release smoke test: starts the built AAB on an emulator before the store upload (stdlib only).

Usage (workflow step on a Linux runner with KVM, from the repo root):
  python3 .github/scripts/android_smoke.py --aab <path to .aab>

Flow: AAB > device APKs (bundletool) > install > launch > watch for WATCH_SECONDS.

Verdicts:
  pass        exit 0  the process is alive and the crash log has no entry for the app
  frozen      exit 0  the first screen appeared and no crash was logged, then the emulator stopped answering
  crash       exit 1  the app crashed (or died twice without a record): the upload must not happen
  unverified  exit 0  emulator, tool or install failure, retried once; the deploy goes on with a warning
  no_signal   exit 1  the app lives but the success signal of its first server call never appeared (twice)

Success signal (optional, one per app), in .github/config/store-guard.json:
  {"launch_check": {"log": "<regex of a log line>"}}   or   {"launch_check": {"screen_text": "<text on screen>"}}
The app starts with no data (a new emulator each attempt), so only the settings inside the build lead to the server.

Off switch: version.yml metadata.template.options.android_smoke_test: false
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

# x86_64 image with Google APIs (apps using Play services start); API 30+ also translates ARM-only libraries
SYSTEM_IMAGE = "system-images;android-35;google_apis;x86_64"
BUNDLETOOL_VERSION = "1.17.2"
BUNDLETOOL_URL = (f"https://github.com/google/bundletool/releases/download/{BUNDLETOOL_VERSION}/"
                  f"bundletool-all-{BUNDLETOOL_VERSION}.jar")
EMULATOR_PORT = "5580"
SERIAL = f"emulator-{EMULATOR_PORT}"
AVD_NAME = "release-smoke"
BOOT_TIMEOUT_SECONDS = 300
WATCH_SECONDS = 30
# Longest wait for the success signal, counted from the launch
SIGNAL_TIMEOUT_SECONDS = 90
GUARD_CONFIG = Path(".github/config/store-guard.json")
POLL_SECONDS = 3
ATTEMPTS = 2
# Lines of a crash stack kept in the run summary
STACK_LINE_LIMIT = 60
# Throwaway signing key for the installed APKs (never used for the upload)
KEY_PASSWORD = "android"
KEY_ALIAS = "smoke"


class SmokeInfraError(Exception):
    """Emulator, tool or install failure: not evidence about the app"""


class SmokeSilentDeath(Exception):
    """The app process is gone and the crash log says nothing"""


def is_enabled(version_yml_text: str) -> bool:
    """version.yml option. Missing key > on"""
    match = re.search(r"^\s+android_smoke_test:\s*[\"']?(true|false)\b", version_yml_text, re.M)
    return not match or match.group(1) == "true"


def find_crash(crash_log: str, package: str) -> str:
    """Crash buffer > stack of this app's first Java or native crash, "" when there is none"""
    lines = crash_log.splitlines()
    process = re.escape(package) + r"(:[\w.]+)?"
    java = re.compile(r"Process: " + process + r",")
    native = re.compile(r">>> " + process + r" <<<")
    for index, line in enumerate(lines):
        if native.search(line):
            return "\n".join(lines[max(index - 3, 0):index + STACK_LINE_LIMIT])
        if "FATAL EXCEPTION" in line and any(java.search(item) for item in lines[index + 1:index + 4]):
            return "\n".join(lines[index:index + STACK_LINE_LIMIT])
    return ""


def is_first_screen_shown(logcat_text: str, package: str) -> bool:
    """Logcat > whether the activity manager reported a first frame of the app"""
    return f"Displayed {package}/" in logcat_text


def run(command: list, timeout: int = 120, check: bool = True, input_text: str | None = None) -> str:
    """Command > combined output. A failure or timeout > SmokeInfraError"""
    try:
        done = subprocess.run([str(item) for item in command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, errors="replace", timeout=timeout, input=input_text)
    except (subprocess.TimeoutExpired, OSError) as error:
        raise SmokeInfraError(f"{Path(str(command[0])).name}: {error}") from error
    if check and done.returncode != 0:
        tail = "\n".join(done.stdout.strip().splitlines()[-15:])
        raise SmokeInfraError(f"{Path(str(command[0])).name} exit {done.returncode}\n{tail}")
    return done.stdout


class SmokeNoSignal(Exception):
    """The app lives, the network works and the success signal never appeared"""


def read_launch_check(config_path: Path) -> dict:
    """store-guard.json > {"log": regex} / {"screen_text": text}, {} when the app names none"""
    if not config_path.is_file():
        return {}
    check = json.loads(config_path.read_text(encoding="utf-8")).get("launch_check") or {}
    named = {key: check[key] for key in ("log", "screen_text") if isinstance(check.get(key), str) and check[key]}
    if check and not named:
        raise ValueError(f"launch_check in {config_path} needs a log or screen_text string")
    if "log" in named:
        re.compile(named["log"])
    return named


def is_signal_seen(emulator: "Emulator", launch_check: dict) -> bool:
    """Every named signal is there: the log line, the screen text (Flutter puts it in content-desc)"""
    if "log" in launch_check and not re.search(launch_check["log"], emulator.streamed_log()):
        return False
    if "screen_text" in launch_check:
        screen = emulator.shell("uiautomator dump /sdcard/smoke.xml >/dev/null && cat /sdcard/smoke.xml", check=False)
        return launch_check["screen_text"] in html.unescape(screen)
    return True


class Emulator:
    """Android SDK tools and one headless emulator under a temporary folder"""

    def __init__(self, sdk_root: Path, work: Path):
        self.work = work
        self.sdkmanager = sdk_root / "cmdline-tools/latest/bin/sdkmanager"
        self.avdmanager = sdk_root / "cmdline-tools/latest/bin/avdmanager"
        self.adb = sdk_root / "platform-tools/adb"
        self.binary = sdk_root / "emulator/emulator"
        self.log_path = work / "emulator.log"
        self.process = None
        self.logcat_path = work / "logcat.txt"
        self.logcat_process = None
        # avdmanager and emulator disagree on the default AVD folder on some runner images
        # (avdmanager ignores the variable when the folder is missing)
        (work / "avd").mkdir(parents=True, exist_ok=True)
        os.environ["ANDROID_AVD_HOME"] = str(work / "avd")

    def install_packages(self) -> None:
        # KVM device is root-only on GitHub runners
        if Path("/dev/kvm").exists() and not os.access("/dev/kvm", os.R_OK | os.W_OK):
            run(["sudo", "chmod", "666", "/dev/kvm"], check=False)
        run([self.sdkmanager, "--licenses"], timeout=120, check=False, input_text="y\n" * 30)
        run([self.sdkmanager, "platform-tools", "emulator", SYSTEM_IMAGE], timeout=600, input_text="y\n" * 30)

    def boot(self) -> None:
        run([self.avdmanager, "create", "avd", "--force", "--name", AVD_NAME, "--package", SYSTEM_IMAGE],
            input_text="no\n")
        with open(self.log_path, "w", encoding="utf-8") as log:
            self.process = subprocess.Popen(
                [str(self.binary), "-avd", AVD_NAME, "-port", EMULATOR_PORT, "-no-window", "-no-audio",
                 "-no-boot-anim", "-no-snapshot", "-gpu", "swiftshader_indirect"],
                stdout=log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + BOOT_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise SmokeInfraError("emulator exited during boot\n" + self.log_tail())
            if self.is_booted():
                return
            time.sleep(POLL_SECONDS)
        raise SmokeInfraError(f"emulator did not boot in {BOOT_TIMEOUT_SECONDS}s\n" + self.log_tail())

    def is_booted(self) -> bool:
        booted = self.shell("getprop sys.boot_completed", check=False).strip() == "1"
        return booted and "package:" in self.shell("pm path android", check=False)

    def shell(self, command: str, check: bool = True) -> str:
        return run([self.adb, "-s", SERIAL, "shell", command], timeout=60, check=check)

    def has_network(self) -> bool:
        """Android itself reached the internet on this emulator"""
        return "VALIDATED" in self.shell("dumpsys connectivity", check=False)

    def crash_log(self) -> str:
        return run([self.adb, "-s", SERIAL, "logcat", "-b", "crash", "-d"], timeout=60)

    def stream_logcat(self) -> None:
        """Clear the device log and copy it to a host file, which survives a frozen emulator"""
        run([self.adb, "-s", SERIAL, "logcat", "-b", "all", "-c"], check=False)
        with open(self.logcat_path, "w", encoding="utf-8") as log:
            self.logcat_process = subprocess.Popen(
                [str(self.adb), "-s", SERIAL, "logcat", "-b", "main,system,crash"],
                stdout=log, stderr=subprocess.STDOUT)

    def streamed_log(self) -> str:
        if not self.logcat_path.is_file():
            return ""
        return self.logcat_path.read_text(encoding="utf-8", errors="replace")

    def log_tail(self) -> str:
        if not self.log_path.is_file():
            return ""
        return "\n".join(self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-15:])

    def stop(self) -> None:
        if self.logcat_process:
            self.logcat_process.kill()
            self.logcat_process = None
        if not self.process:
            return
        run([self.adb, "-s", SERIAL, "emu", "kill"], timeout=30, check=False)
        try:
            self.process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.process.kill()
        self.process = None


class Bundle:
    """The AAB under test, handled with bundletool"""

    def __init__(self, aab: Path, work: Path):
        self.aab = aab
        self.work = work
        self.jar = work / "bundletool.jar"
        self.keystore = work / "smoke.keystore"

    def prepare(self) -> str:
        """Download bundletool and make the signing key > package name"""
        try:
            urllib.request.urlretrieve(BUNDLETOOL_URL, self.jar)
        except OSError as error:
            raise SmokeInfraError(f"bundletool download failed: {error}") from error
        run(["keytool", "-genkeypair", "-keystore", self.keystore, "-storepass", KEY_PASSWORD, "-keypass",
             KEY_PASSWORD, "-alias", KEY_ALIAS, "-keyalg", "RSA", "-validity", "1", "-dname", "CN=smoke"])
        output = run(["java", "-jar", self.jar, "dump", "manifest", f"--bundle={self.aab}",
                      "--xpath=/manifest/@package"])
        return output.strip().splitlines()[-1]

    def install(self, emulator: Emulator) -> None:
        apks = self.work / "smoke.apks"
        apks.unlink(missing_ok=True)
        device = [f"--adb={emulator.adb}", f"--device-id={SERIAL}"]
        run(["java", "-jar", self.jar, "build-apks", f"--bundle={self.aab}", f"--output={apks}",
             "--connected-device", *device, f"--ks={self.keystore}", f"--ks-pass=pass:{KEY_PASSWORD}",
             f"--ks-key-alias={KEY_ALIAS}", f"--key-pass=pass:{KEY_PASSWORD}"], timeout=300)
        run(["java", "-jar", self.jar, "install-apks", f"--apks={apks}", *device], timeout=300)


def launch_and_watch(emulator: Emulator, package: str, launch_check: dict) -> str:
    """Start the launcher activity and watch > crash stack, or "" for a live app that gave its signal"""
    emulator.stream_logcat()
    started = emulator.shell(f"monkey -p {package} -c android.intent.category.LAUNCHER 1", check=False)
    if "No activities found" in started:
        raise SmokeInfraError(f"{package} has no launcher activity")
    launched_at = time.monotonic()
    is_signalled = not launch_check
    while True:
        time.sleep(POLL_SECONDS)
        stack = find_crash(emulator.crash_log(), package)
        if stack:
            return stack
        is_signalled = is_signalled or is_signal_seen(emulator, launch_check)
        watched = time.monotonic() - launched_at
        if watched >= (WATCH_SECONDS if is_signalled else max(SIGNAL_TIMEOUT_SECONDS, WATCH_SECONDS)):
            break
    if emulator.shell(f"pidof {package}", check=False).strip():
        if is_signalled:
            return ""
        if not emulator.has_network():
            raise SmokeInfraError("the emulator has no internet: the success signal cannot be judged")
        raise SmokeNoSignal(f"no success signal in {SIGNAL_TIMEOUT_SECONDS}s: {json.dumps(launch_check, ensure_ascii=False)}")
    # A frozen emulator also answers nothing to pidof
    if not emulator.is_booted():
        raise SmokeInfraError("emulator stopped responding")
    raise SmokeSilentDeath(run([emulator.adb, "-s", SERIAL, "logcat", "-d", "-t", str(STACK_LINE_LIMIT)],
                               check=False))


def check_app(emulator: Emulator, bundle: Bundle, launch_check: dict) -> tuple[str, str, str]:
    """Run the attempts > (verdict, package, detail)"""
    package = ""
    reason = ""
    silent_deaths = 0
    missed_signals = 0
    frozen_reason = ""
    for attempt in range(1, ATTEMPTS + 1):
        emulator.logcat_path.unlink(missing_ok=True)
        try:
            if not package:
                emulator.install_packages()
                package = bundle.prepare()
            emulator.boot()
            log_phase("emulator booted")
            bundle.install(emulator)
            log_phase("app installed")
            stack = launch_and_watch(emulator, package, launch_check)
            return ("crash", package, stack) if stack else ("pass", package, "")
        except SmokeNoSignal as missed:
            missed_signals += 1
            reason = str(missed)
            print(f"::warning title=Release smoke test::attempt {attempt}: {reason}")
        except SmokeSilentDeath as death:
            silent_deaths += 1
            reason = f"the process ended without a crash record\n{death}"
            print(f"::warning title=Release smoke test::attempt {attempt}: the app process is gone, no crash record")
        except SmokeInfraError as error:
            reason = str(error)
            print(f"::warning title=Release smoke test::attempt {attempt} could not check the app: {reason.splitlines()[0]}")
            print(reason)
            # What the device logged before it stopped answering
            streamed = emulator.streamed_log()
            stack = find_crash(streamed, package) if package else ""
            if stack:
                return "crash", package, stack
            # A first screen says nothing about the server: with a signal named, only the signal counts
            if package and not launch_check and is_first_screen_shown(streamed, package):
                frozen_reason = reason
        finally:
            emulator.stop()
    if silent_deaths == ATTEMPTS:
        return "crash", package, reason
    if missed_signals == ATTEMPTS:
        return "no_signal", package, reason
    if frozen_reason:
        return "frozen", package, frozen_reason
    return "unverified", package, reason


def log_phase(name: str) -> None:
    print(f"[release smoke] {name} at {int(time.monotonic() - STARTED)}s", flush=True)


def report(verdict: str, package: str, detail: str, launch_check: dict | None = None) -> int:
    """Log, run annotation and step summary > exit code"""
    seconds = int(time.monotonic() - STARTED)
    headline = {
        "pass": f"✅ `{package}` started and stayed alive for {WATCH_SECONDS}s.",
        "crash": f"❌ `{package}` crashed on launch. Nothing was uploaded to the store.",
        "frozen": (f"⚠️ `{package}` drew its first screen and no crash was logged, then the **emulator froze**. "
                   f"Startup is confirmed; staying alive for {WATCH_SECONDS}s is not. The deploy goes on."),
        "unverified": "⚠️ The app was **not checked** (emulator or tooling failure). The deploy goes on.",
        "no_signal": (f"❌ `{package}` started from a fresh install but never gave its success signal. "
                      "Nothing was uploaded to the store."),
    }[verdict]
    if verdict == "pass":
        headline += (" Fresh install reached the server (success signal seen)." if launch_check else
                     " The first server call was **not checked**: no launch_check in store-guard.json.")
    summary = f"### Release smoke test\n\n{headline}\n\nTime: {seconds}s\n"
    if detail:
        detail = "\n".join(detail.splitlines()[:STACK_LINE_LIMIT])
        summary += f"\n```\n{detail}\n```\n"
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(summary)
    print(summary)
    if verdict == "crash":
        print("::error title=Release smoke test::The release build crashes on launch. The stack is in the run summary.")
        return 1
    if verdict == "no_signal":
        print("::error title=Release smoke test::A fresh install did not reach the success signal. Check the server "
              "address inside the build and the launch_check value.")
        return 1
    if verdict == "frozen":
        print("::warning title=Release smoke test::First screen shown, no crash, but the emulator froze before "
              "the watch ended. Uploading.")
    if verdict == "unverified":
        print("::warning title=Release smoke test::The release build was not checked. Uploading without the smoke test.")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--aab", required=True)
    args = parser.parse_args(argv)

    # Off switch and input check
    version_yml = Path("version.yml")
    if version_yml.is_file() and not is_enabled(version_yml.read_text(encoding="utf-8")):
        print("::notice title=Release smoke test::Off (version.yml android_smoke_test: false).")
        return 0
    aab = Path(args.aab).resolve()
    if not aab.is_file():
        print(f"::error title=Release smoke test::AAB not found: {args.aab}")
        return 1

    try:
        launch_check = read_launch_check(GUARD_CONFIG)
    except (ValueError, re.error, AttributeError, OSError) as error:
        print(f"::error title=Release smoke test::{error}")
        return 1

    work = Path(tempfile.mkdtemp(prefix="release-smoke-"))
    try:
        sdk_root = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
        if not sdk_root:
            return report("unverified", "", "ANDROID_HOME is not set")
        return report(*check_app(Emulator(Path(sdk_root), work), Bundle(aab, work), launch_check), launch_check)
    except Exception as error:  # a fault of this script says nothing about the app
        return report("unverified", "", f"{type(error).__name__}: {error}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


STARTED = time.monotonic()

if __name__ == "__main__":
    sys.exit(main())
