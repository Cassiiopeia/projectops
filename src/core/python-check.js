// Is there a Python 3 the skills can run on? Same rules as hooks/python_check.sh and .ps1.
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";

export const PYTHON_MINIMUM_VERSION = readFileSync(new URL("./python-minimum.txt", import.meta.url), "utf8").trim();
export const PYTHON_DOWNLOAD_URL = "https://www.python.org/downloads/";

const VERSION_PROBE = 'import sys;print("%d.%d"%sys.version_info[:2])';
const PROBE_TIMEOUT_MILLISECONDS = 5000;
const CANDIDATES = [["python3", []], ["python", []], ["py", ["-3"]]];
const LINUX_INSTALL_COMMANDS = [
  ["apt-get", "sudo apt-get install -y python3"],
  ["dnf", "sudo dnf install -y python3"],
  ["pacman", "sudo pacman -S python"],
  ["zypper", "sudo zypper install python3"],
  ["apk", "sudo apk add python3"],
];

function run(command, args) {
  return spawnSync(command, args, { encoding: "utf8", timeout: PROBE_TIMEOUT_MILLISECONDS, stdio: ["ignore", "pipe", "ignore"] });
}

// Full path of a command, or "" when it is not on PATH
function locate(command, platform, runner) {
  const found = platform === "win32" ? runner("where", [command]) : runner("/bin/sh", ["-c", 'command -v "$1"', "sh", command]);
  return found.status === 0 ? String(found.stdout).split(/\r?\n/)[0].trim() : "";
}

function isAtLeast(version, minimum) {
  const [major, minor] = version.split(".").map(Number);
  const [needMajor, needMinor] = minimum.split(".").map(Number);
  return major > needMajor || (major === needMajor && minor >= needMinor);
}

// > { state: "ok" | "missing" | "store_stub" | "too_old", version: found version or null }
export function probePython({ platform = process.platform, runner = run } = {}) {
  let newestOldVersion = null;
  let hasStoreStub = false;
  for (const [command, options] of CANDIDATES) {
    const path = locate(command, platform, runner);
    if (!path) continue;
    // The macOS placeholder opens an "install developer tools" dialog when run without them
    if (platform === "darwin" && path === "/usr/bin/python3" && runner("xcode-select", ["-p"]).status !== 0) continue;
    const probe = runner(path, [...options, "-E", "-c", VERSION_PROBE]);
    const version = String(probe.stdout ?? "").trim();
    if (probe.status !== 0 || !/^\d+\.\d+$/.test(version)) {
      if (path.includes("WindowsApps")) hasStoreStub = true;
      continue;
    }
    if (isAtLeast(version, PYTHON_MINIMUM_VERSION)) return { state: "ok", version };
    newestOldVersion ??= version;
  }
  if (newestOldVersion) return { state: "too_old", version: newestOldVersion };
  return { state: hasStoreStub ? "store_stub" : "missing", version: null };
}

// One install command for this computer, or null when only the download page applies
export function pythonInstallCommand({ platform = process.platform, runner = run } = {}) {
  const has = (command) => Boolean(locate(command, platform, runner));
  if (platform === "darwin") return has("brew") ? "brew install python" : null;
  if (platform === "win32") return has("winget") ? 'winget install -e --id Python.Python.3.13 --override "/passive PrependPath=1"' : null;
  return LINUX_INSTALL_COMMANDS.find(([tool]) => has(tool))?.[1] ?? null;
}
