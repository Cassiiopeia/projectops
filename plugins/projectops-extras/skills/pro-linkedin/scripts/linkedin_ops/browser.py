"""Run the page engine in the pro-launch browser: `web open` and `web script` through pro-launch's CLI"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from linkedin_ops import projectops_paths, recipes, store

LAUNCH_CLI_ENV = "PRO_LINKEDIN_LAUNCH_CLI"
ENGINE_PATHS = [Path(__file__).with_name(name) for name in ("page_engine.py", "page_confirm.py", "page_reads.py")]
SCRIPT_TIMEOUT_SECONDS = 120


class BrowserError(RuntimeError):
    def __init__(self, code: str, message: str, next_step: str | None = None):
        super().__init__(message)
        self.code, self.next_step = code, next_step


def launch_command() -> list[str]:
    """Explicit path > this checkout > the fixed entry points"""
    explicit = os.environ.get(LAUNCH_CLI_ENV)
    candidates = [Path(explicit)] if explicit else []
    parents = Path(__file__).resolve().parents
    if len(parents) > 6:
        candidates.append(parents[6] / "skills" / "pro-launch" / "scripts" / "launch_cli.py")
    bin_folder = projectops_paths.bin_dir()
    candidates.append(bin_folder / "launch_cli.py")
    for candidate in candidates:
        if candidate.is_file():
            return [sys.executable, str(candidate)]
    general = bin_folder / "projectops_cli.py"
    if general.is_file():
        return [sys.executable, str(general), "launch"]
    raise BrowserError("launch_not_found", "pro-launch scripts were not found",
                       "install the projectops plugin, then run any pro-launch command once")


def _session_root() -> Path:
    """A fixed folder, so every repo and session shares one browser state for this skill"""
    root = store.work_folder() / "session"
    root.mkdir(parents=True, exist_ok=True)
    return root


def launch(arguments: list[str], stdin: str | None = None, timeout: int = SCRIPT_TIMEOUT_SECONDS) -> dict:
    command = [*launch_command(), "web", *arguments, "--root", str(_session_root())]
    try:
        finished = subprocess.run(command, input=stdin, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=timeout + 60,
                                  env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired as error:
        raise BrowserError("browser_timeout", "pro-launch did not answer in time", "status") from error
    lines = [line for line in finished.stdout.splitlines() if line.startswith("{")]
    if not lines:
        raise BrowserError("launch_failed", (finished.stderr or "no output").strip().splitlines()[-1][:300], "doctor")
    return json.loads(lines[-1])


def open_window(url_path: str) -> dict:
    settings = store.settings()
    arguments = ["open", "--profile", settings["browser_profile"], "--url", recipes.base_url() + url_path]
    if settings["headed"]:
        arguments.append("--headed")
    return launch(arguments)


def run_engine(plan: dict, timeout: int = SCRIPT_TIMEOUT_SECONDS) -> dict:
    """Send the page script plus this plan to `web script`; returns the engine's result"""
    engine = "\n".join(path.read_text(encoding="utf-8") for path in ENGINE_PATHS)
    plan = {**plan, "base": recipes.base_url()}
    snippet = f"{engine}\nresult = run(page, json.loads({json.dumps(plan, ensure_ascii=False)!r}))\n"
    reply = launch(["script", "--timeout", str(timeout), "--confirm-mutating"], stdin=snippet, timeout=timeout)
    if not reply.get("ok"):
        code = str(reply.get("code"))
        if code in ("not_open", "browser_gone", "no_browser", "browser_not_open", "tab_gone"):
            raise BrowserError("browser_not_open", "the LinkedIn browser window is not open", "login")
        raise BrowserError(code, str(reply.get("error") or reply.get("summary")), "status")
    result = reply.get("result")
    if not isinstance(result, dict):
        raise BrowserError("engine_no_result", "the page script returned nothing", "status")
    return result
