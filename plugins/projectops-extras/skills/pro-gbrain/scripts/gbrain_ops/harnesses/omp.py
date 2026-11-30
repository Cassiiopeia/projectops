"""omp (oh-my-pi) bridge: stdio gbrain entry in <agent>/mcp.json + a recall extension running GBrain's own hook.
Profiles and flags: references/management-cli.md (manage harness --harness omp)."""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

from .. import common, runtime
from . import receipts
from .base import HarnessAdapter

TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "templates" / "omp" / "gbrain-recall.ts.tmpl"
EXTENSION_NAME = "gbrain-recall.ts"
MCP_ENTRY_NAME = "gbrain"
# Same server command GBrain registers for Claude Code
SERVE_ARGUMENTS = ["serve", "--surface", "starter", "--advertise", "verbs"]


def _profiles(args) -> list[Path]:
    if getattr(args, "config_dir", None):
        return [Path(folder).expanduser() for folder in args.config_dir]
    if getattr(args, "gbrain_home", None):
        return [Path(args.gbrain_home).expanduser() / "omp" / "agent"]
    default = common.home() / ".omp" / "agent"
    selected = os.environ.get("PI_CODING_AGENT_DIR")
    if getattr(args, "all_profiles", False):
        folders = [default] + ([Path(selected)] if selected else [])
    else:
        folders = [Path(selected) if selected else default]
    unique = []
    for folder in folders:
        if folder.resolve() not in [known.resolve() for known in unique]:
            unique.append(folder)
    return unique


def _read_mcp(path: Path) -> dict | None:
    """mcp.json as a dict; {} when missing; None when unreadable (never overwritten then)"""
    if not path.exists():
        return {}
    return common.read_json(path)


def _custom_extensions(profile: Path) -> list[str]:
    """Other extensions in this profile that already talk to GBrain (a user's own recall or capture)"""
    folder = profile / "extensions"
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.glob("*.ts")):
        if path.name == EXTENSION_NAME:
            continue
        if "gbrain" in path.read_text(encoding="utf-8", errors="replace").lower():
            found.append(path.name)
    return found


def _render_extension(launcher: str) -> str:
    return TEMPLATE_PATH.read_text(encoding="utf-8").replace("__GBRAIN_LAUNCHER__", json.dumps(launcher))


class OmpHarness(HarnessAdapter):
    name = "omp"
    label = "omp (oh-my-pi)"
    aliases = ("oh-my-pi",)

    def _inspect(self, profile: Path, launcher: str | None) -> dict:
        """One profile: what is wired, what the bridge owns, and the steps a wire would take"""
        mcp_path = profile / "mcp.json"
        extension_path = profile / "extensions" / EXTENSION_NAME
        mcp = _read_mcp(mcp_path)
        entry = ((mcp or {}).get("mcpServers") or {}).get(MCP_ENTRY_NAME)
        receipt = receipts.read(self.name, profile)
        owned = receipts.owned_files(receipt)
        custom = _custom_extensions(profile)
        steps = []
        if mcp is None:
            steps.append({"step": "skip_mcp", "reason": f"{mcp_path} is not valid JSON; fix it by hand"})
        elif entry is None:
            steps.append({"step": "add_mcp_entry", "file": str(mcp_path), "name": MCP_ENTRY_NAME})
        if custom:
            steps.append({"step": "skip_recall", "reason": "custom_extension", "extensions": custom})
        elif not extension_path.exists():
            steps.append({"step": "write_extension", "file": str(extension_path)})
        elif str(extension_path) not in owned:
            steps.append({"step": "skip_recall", "reason": f"{EXTENSION_NAME} exists and was not written by projectops"})
        state = ("custom_extension" if custom else "bridge" if receipt else
                 "wired" if entry is not None else "not_installed")
        return {"profile": str(profile), "state": state, "mcp_entry": entry is not None,
                "recall": "custom" if custom else "bridge" if str(extension_path) in owned else
                          "unknown_file" if extension_path.exists() else "none",
                "steps": steps, "launcher": launcher}

    def status(self, args) -> dict:
        env, _ = runtime.environment(args)
        launcher = runtime.executable(env)
        profiles = [self._inspect(profile, launcher) for profile in _profiles(args)]
        return {"ok": True, "code": "bridge_status", "harness": self.name, "profiles": profiles,
                "summary": ", ".join(f"{Path(item['profile']).parent.name}: {item['state']}" for item in profiles)}

    def wire(self, args) -> dict:
        env, _ = runtime.environment(args)
        launcher = runtime.executable(env)
        if launcher is None:
            raise common.StepError("gbrain_missing", "GBrain is not installed or executable", "manage install")
        plans = [self._inspect(profile, launcher) for profile in _profiles(args)]
        writes = [plan for plan in plans if any(step["step"] in ("add_mcp_entry", "write_extension") for step in plan["steps"])]
        if not getattr(args, "apply", False):
            return {"ok": True, "code": "plan" if writes else "up_to_date", "harness": self.name, "profiles": plans,
                    "effects": ["add a stdio gbrain entry to mcp.json", f"write extensions/{EXTENSION_NAME} (per-prompt recall)"],
                    "next": "repeat with --apply --yes" if writes else None}
        if not getattr(args, "yes", False):
            raise common.StepError("needs_consent", "applying this plan requires --yes", "repeat with --apply --yes")
        results = [self._apply(Path(plan["profile"]), plan, launcher) for plan in writes]
        return {"ok": True, "code": "wired" if results else "up_to_date", "harness": self.name, "profiles": results,
                "next": "restart omp sessions in the changed profiles"}

    def _apply(self, profile: Path, plan: dict, launcher: str) -> dict:
        step_names = {step["step"] for step in plan["steps"]}
        previous = receipts.read(self.name, profile) or {}
        written = [Path(item["path"]) for item in previous.get("files") or []]
        mcp_entry = previous.get("mcp_entry")
        backup = None
        if "add_mcp_entry" in step_names:
            mcp_path = profile / "mcp.json"
            mcp = _read_mcp(mcp_path) or {}
            if mcp_path.exists():
                backup = mcp_path.with_name(f"mcp.json.bak-pro-gbrain-{time.strftime('%Y%m%d%H%M%S')}")
                shutil.copy2(mcp_path, backup)
            value = {"type": "stdio", "command": launcher, "args": SERVE_ARGUMENTS}
            mcp.setdefault("mcpServers", {})[MCP_ENTRY_NAME] = value
            profile.mkdir(parents=True, exist_ok=True)
            mcp_path.write_text(json.dumps(mcp, ensure_ascii=False, indent="\t") + "\n", encoding="utf-8")
            mcp_entry = {"file": str(mcp_path), "name": MCP_ENTRY_NAME, "value": value}
        if "write_extension" in step_names:
            extension_path = profile / "extensions" / EXTENSION_NAME
            extension_path.parent.mkdir(parents=True, exist_ok=True)
            extension_path.write_text(_render_extension(launcher), encoding="utf-8")
            written.append(extension_path)
        receipt = receipts.write(self.name, profile, written, mcp_entry)
        return {"profile": str(profile), "code": "wired", "steps": sorted(step_names),
                "backup": str(backup) if backup else None, "receipt": str(receipt)}

    def remove(self, args) -> dict:
        """Undo only what the receipt records and still matches; anything changed since is reported, not deleted"""
        results = []
        for profile in _profiles(args):
            receipt = receipts.read(self.name, profile)
            if not receipt:
                results.append({"profile": str(profile), "code": "nothing_to_remove"})
                continue
            owned = receipts.owned_files(receipt)
            files = [{"path": item["path"], "action": "delete" if item["path"] in owned else "keep_changed"}
                     for item in receipt.get("files") or []]
            entry = receipt.get("mcp_entry")
            mcp_action = None
            if entry:
                current = (((_read_mcp(Path(entry["file"])) or {}).get("mcpServers") or {}).get(entry["name"]))
                mcp_action = "delete" if current == entry["value"] else "keep_changed" if current else "already_gone"
            results.append({"profile": str(profile), "code": "plan", "files": files, "mcp_entry": mcp_action})
        if not getattr(args, "apply", False):
            pending = any(item["code"] == "plan" for item in results)
            return {"ok": True, "code": "plan" if pending else "nothing_to_remove", "harness": self.name,
                    "profiles": results, "next": "repeat with --remove --apply --yes" if pending else None}
        if not getattr(args, "yes", False):
            raise common.StepError("needs_consent", "removal requires --yes", "repeat with --remove --apply --yes")
        for item in results:
            if item["code"] != "plan":
                continue
            profile = Path(item["profile"])
            receipt = receipts.read(self.name, profile)
            for file in item["files"]:
                if file["action"] == "delete":
                    Path(file["path"]).unlink(missing_ok=True)
            if item["mcp_entry"] == "delete":
                mcp_path = Path(receipt["mcp_entry"]["file"])
                mcp = _read_mcp(mcp_path) or {}
                mcp.get("mcpServers", {}).pop(receipt["mcp_entry"]["name"], None)
                mcp_path.write_text(json.dumps(mcp, ensure_ascii=False, indent="\t") + "\n", encoding="utf-8")
            receipts.delete(self.name, profile)
            item["code"] = "removed"
        return {"ok": True, "code": "removed", "harness": self.name, "profiles": results,
                "next": "restart omp sessions in the changed profiles"}
