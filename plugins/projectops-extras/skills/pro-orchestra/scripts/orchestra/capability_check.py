"""`runtime check` — the capability list of an app against what is installed: which commands and tools are new or gone

The list is runtimes/<name>_capabilities.json. Commands are read from the app's own --help; tool names exist only inside
a session, so they are compared when the caller passes them (--tools-file).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import runtimes

CAPABILITIES_FOLDER = Path(__file__).resolve().parent / "runtimes"
SURFACE_CLI = "cli"
SURFACE_TOOL = "tool"


def cmd_runtime_check(args) -> dict:
    tools = _tool_names(args.tools_file) if args.tools_file else None
    if args.tools_file and tools is None:
        return {"ok": False, "code": "bad_tools_file", "summary": "The tools file is not a JSON list of tool names.",
                "next": 'write ["create_agent", ...] to the file'}
    reports = [report for report in (_report(runtimes.get(name), tools) for name in runtimes.names()) if report]
    changed = sum(len(report["new"]) + len(report["gone"]) for report in reports)
    words = "; ".join(f"{report['runtime']} {report['installed'] or 'not installed'} (list made with {report['checked_with']}): "
                      f"{len(report['new'])} new, {len(report['gone'])} gone" for report in reports)
    return {"ok": True, "code": "ok", "runtimes": reports, "changed": changed, "summary": words or "no capability list",
            "next": "add the new ones to the list with a class, drop the gone ones" if changed else None}


def _report(runtime, tools: list | None) -> dict | None:
    """One app: its list against its installed commands (and tools when given); None when it keeps no list"""
    file_name = getattr(runtime, "capabilities_file", None)
    if not file_name:
        return None
    listed = json.loads((CAPABILITIES_FOLDER / file_name).read_text(encoding="utf-8"))
    names = {surface: {entry["name"] for entry in listed["entries"] if entry["surface"] == surface}
             for surface in (SURFACE_CLI, SURFACE_TOOL)}
    installed = runtime.installed_commands({name.split()[0] for name in names[SURFACE_CLI] if " " in name})
    new, gone = [], []
    version = None
    if installed:
        version, commands = installed
        # A bare group name ("agent") is no command of its own when its subcommands are known
        commands -= {name for name in commands
                     if any(other.startswith(f"{name} ") for other in commands | names[SURFACE_CLI])}
        new += sorted(commands - names[SURFACE_CLI])
        gone += sorted(names[SURFACE_CLI] - commands)
    if tools is not None:
        new += [f"tool {name}" for name in sorted(set(tools) - names[SURFACE_TOOL])]
        gone += [f"tool {name}" for name in sorted(names[SURFACE_TOOL] - set(tools))]
    return {"runtime": runtime.name, "installed": version, "checked_with": listed.get("checked_with"), "new": new, "gone": gone,
            "tools_checked": tools is not None}


def _tool_names(path: str) -> list | None:
    try:
        names = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return names if isinstance(names, list) and all(isinstance(name, str) for name in names) else None


def register(commands, common: argparse.ArgumentParser) -> None:
    runtime = commands.add_parser("runtime", help="what an app offers: check the capability list against the installed app")
    actions = runtime.add_subparsers(dest="runtime_action", required=True)
    check = actions.add_parser("check", parents=[common], help="commands and tools that are new or gone")
    check.add_argument("--tools-file", help="JSON list of the app's tool names as this session sees them")
    check.set_defaults(handler=cmd_runtime_check)
