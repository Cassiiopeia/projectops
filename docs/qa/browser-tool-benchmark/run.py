"""Run one benchmark cell: a fresh headless agent, one tool, one fixture task. Windows only.

usage: python run.py --tool {launch,chrome} --task {tiny,heavy} --rep N --bench-dir DIR
Repeats of the same tool+task share DIR/<tool>-<task> (tool memory and browser profile); nothing else is shared.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import fixture

PLUGINS = Path.home() / ".claude" / "plugins" / "cache"
LAUNCH_PLUGIN = PLUGINS / "projectops-marketplace" / "projectops" / "4.135.2"
CHROME_PLUGIN = PLUGINS / "superpowers-marketplace" / "superpowers-chrome" / "3.3.0"
REAL_VENV = Path.home() / ".projectops" / "work" / "launch" / ".venv"
TOOL_TEXT = {
    "launch": "Do all browser work with the pro-launch skill (projectops plugin).",
    "chrome": "Do all browser work with the superpowers-chrome plugin (its use_browser MCP tool).",
}
MODEL, EFFORT, BUDGET_USD, TIMEOUT_S = "claude-sonnet-5-5", "medium", "2.5", 900
DROPPED_PREFIXES = ("PASEO", "ORCA", "CLAUDECODE", "CLAUDE_PLUGIN", "CLAUDE_CODE_ENTRYPOINT",
                    "CLAUDE_CODE_SSE", "CLAUDE_CODE_SESSION", "PROJECT_ROOT", "PROJECTOPS", "CHROME_WS")


def prepare(lineage: Path):
    work, home, cache = lineage / "work", lineage / "home", lineage / "cache"
    for folder in (work, home / "work" / "launch", cache):
        folder.mkdir(parents=True, exist_ok=True)
    venv = home / "work" / "launch" / ".venv"
    if not venv.exists():
        subprocess.run(["cmd", "/c", "mklink", "/J", str(venv), str(REAL_VENV)], check=True, capture_output=True)
    if not (work / ".git").exists():
        subprocess.run(["git", "init", "-q", str(work)], check=True)
    image = work / "award.png"
    image.write_bytes(fixture.png_bytes())
    return work, home, cache, image


def pin_launch_code(env: dict, plugin: Path, work: Path):
    """pro-launch has two entry points with their own lookup, so both are pinned, then checked before the run."""
    env["PROJECTOPS_LAUNCH_SCRIPTS"] = str(plugin / "skills" / "pro-launch" / "scripts")
    env["PROJECTOPS_SKILLS_ROOT"] = str(plugin)
    probe = ("import importlib.util, pathlib, sys\n"
             "def load(name):\n"
             "    path = pathlib.Path.home() / '.projectops' / 'bin' / (name + '.py')\n"
             "    spec = importlib.util.spec_from_file_location(name, path)\n"
             "    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); return module\n"
             "print(load('projectops_cli').resolve_scripts_dir('launch'))\n")
    found = subprocess.run([sys.executable, "-c", probe], cwd=work, env=env, capture_output=True, text=True, check=True)
    if Path(found.stdout.strip()).resolve() != Path(env["PROJECTOPS_LAUNCH_SCRIPTS"]).resolve():
        sys.exit(f"projectops_cli would run {found.stdout.strip()}, not {env['PROJECTOPS_LAUNCH_SCRIPTS']}")


def memory_snapshot(home: Path) -> list:
    root = home / "work" / "launch"
    found = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".venv" and "profile" not in d]
        for name in files:
            if name.endswith((".json", ".md")):
                path = Path(folder) / name
                found.append({"file": str(path.relative_to(root)), "bytes": path.stat().st_size})
    return found


def stop_own_browsers(lineage: Path):
    """Close only browsers whose profile lives inside this lineage folder."""
    script = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -in 'chrome.exe','msedge.exe' -and "
              f"$_.CommandLine -like '*{lineage}*' }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force "
              "-ErrorAction SilentlyContinue }")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True)
    time.sleep(2)


def command(tool: str, lineage: Path, launch_plugin: Path) -> list:
    servers = {}
    if tool == "chrome":
        entry = CHROME_PLUGIN / "mcp" / "dist" / "index.js"
        servers["chrome"] = {"command": "node", "args": [str(entry)]}
    config = lineage / "mcp.json"
    config.write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
    allowed = "Bash Read Write Skill" + (" mcp__chrome" if servers else "")
    plugin = CHROME_PLUGIN if tool == "chrome" else launch_plugin
    return ["claude", "-p", "--model", MODEL, "--effort", EFFORT, "--setting-sources", "",
            "--strict-mcp-config", "--mcp-config", str(config), "--plugin-dir", str(plugin),
            "--tools", "Bash,Read,Write,Skill", "--allowedTools", allowed, "--output-format", "stream-json",
            "--verbose", "--no-session-persistence", "--max-budget-usd", BUDGET_USD]


def summarize(transcript: Path) -> dict:
    calls, errors, result, repeats, previous = [], 0, {}, 0, None
    for line in transcript.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "result":
            result = event
        content = (event.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_use":
                signature = block["name"] + json.dumps(block.get("input"), sort_keys=True)
                repeats += signature == previous
                previous = signature
                calls.append(block["name"])
            elif block.get("type") == "tool_result":
                text = json.dumps(block.get("content"), ensure_ascii=False)
                errors += bool(block.get("is_error")) or '\\"ok\\": false' in text or '\\"ok\\":false' in text
    usage = result.get("usage") or {}
    return {
        "tool_calls": len(calls), "calls_by_name": {n: calls.count(n) for n in set(calls)},
        "error_results": errors, "identical_repeats": repeats, "turns": result.get("num_turns"),
        "agent_s": round((result.get("duration_ms") or 0) / 1000, 1),
        "api_s": round((result.get("duration_api_ms") or 0) / 1000, 1),
        "tokens_new": sum(usage.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens")),
        "tokens_cache_read": usage.get("cache_read_input_tokens"), "tokens_out": usage.get("output_tokens"),
        "cost_usd": round(result.get("total_cost_usd") or 0, 4), "ended": result.get("subtype"),
        "answer": result.get("result") or "",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tool", choices=list(TOOL_TEXT), required=True)
    parser.add_argument("--task", choices=["tiny", "heavy"], required=True)
    parser.add_argument("--rep", type=int, required=True)
    parser.add_argument("--bench-dir", required=True)
    parser.add_argument("--launch-plugin", help="run pro-launch from this checkout instead of the installed release")
    args = parser.parse_args()

    bench = Path(args.bench_dir).resolve()
    lineage = bench / f"{args.tool}-{args.task}"
    work, home, cache, image = prepare(lineage)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(DROPPED_PREFIXES)}
    env.update(PROJECTOPS_HOME=str(home), XDG_CACHE_HOME=str(cache), CHROME_WS_PROFILE="bench",
               CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", CLAUDE_CODE_DISABLE_CLAUDE_MDS="1", PYTHONIOENCODING="utf-8")
    launch_plugin = Path(args.launch_plugin).resolve() if args.launch_plugin else LAUNCH_PLUGIN
    pin_launch_code(env, launch_plugin, work)
    prompt = f"{fixture.task_prompt(args.task, image)}\n\n{TOOL_TEXT[args.tool]}"
    name = f"{args.tool}-{args.task}-r{args.rep}"
    transcript = bench / f"{name}.jsonl"

    stop_own_browsers(lineage)
    server = fixture.start_server()
    fixture.STATE.reset(args.task)
    memory_before = memory_snapshot(home)
    started = time.time()
    timed_out = False
    with transcript.open("w", encoding="utf-8") as output:
        process = subprocess.Popen(command(args.tool, lineage, launch_plugin), cwd=work, env=env, stdin=subprocess.PIPE,
                                   stdout=output, stderr=subprocess.STDOUT, encoding="utf-8", shell=False)
        try:
            process.communicate(prompt, timeout=TIMEOUT_S)
        except subprocess.TimeoutExpired:
            timed_out = True
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    wall = round(time.time() - started, 1)
    summary = summarize(transcript)
    record = {"run": name, "tool": args.tool, "task": args.task, "rep": args.rep, "wall_s": wall,
              "timed_out": timed_out, "profile": Path(env.get("CLAUDE_CONFIG_DIR") or ".claude").name,
              "launch_code": "checkout" if args.launch_plugin else LAUNCH_PLUGIN.name,
              **fixture.check(args.task, summary["answer"], image), **summary,
              "memory_before": memory_before, "memory_after": memory_snapshot(home)}
    server.shutdown()
    stop_own_browsers(lineage)
    with (bench / "results.jsonl").open("a", encoding="utf-8") as results:
        results.write(json.dumps(record, ensure_ascii=False) + "\n")
    brief = {k: v for k, v in record.items() if k not in ("answer", "memory_before", "memory_after")}
    brief.update(memory_files_before=len(memory_before), memory_files_after=len(record["memory_after"]))
    print(json.dumps(brief, ensure_ascii=False))


if __name__ == "__main__":
    main()
