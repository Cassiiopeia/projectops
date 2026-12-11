"""omp-hook: install, inspect, and cleanly remove the omp (oh-my-pi) usage-guard TypeScript extension.
Tracks a sha256 receipt under work_dir("usage-guard")/omp-hooks so remove never deletes user-edited files.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from . import config, projectops_paths

TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "omp" / "usage-guard.ts.tmpl"
EXTENSION_NAME = "usage-guard.ts"
SKILL_NAME = "usage-guard"
RECEIPTS_FOLDER = "omp-hooks"


def _resolve_config_dir(raw: str | None) -> Path:
    if raw:
        return Path(raw).expanduser().resolve()
    env_dir = os.environ.get("PI_CODING_AGENT_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return (Path.home() / ".omp" / "agent").resolve()


def _receipt_path(config_dir: Path) -> Path:
    digest = hashlib.sha256(str(config_dir).encode("utf-8")).hexdigest()[:24]
    return projectops_paths.work_dir(SKILL_NAME) / RECEIPTS_FOLDER / f"{digest}.json"


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read_receipt(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _usage_cli_args() -> list[str]:
    stable_entrypoint = projectops_paths.bin_dir() / "projectops_cli.py"
    if stable_entrypoint.is_file():
        return [str(stable_entrypoint), SKILL_NAME]
    return [str(Path(__file__).resolve().parent.parent / "usage_cli.py")]


def _render_extension(profile_alias: str | None) -> str:
    python_cmd = sys.executable or ("python" if os.name == "nt" else "python3")
    cfg_path = str(config.config_path())
    body = TEMPLATE_PATH.read_text(encoding="utf-8")
    replacements = {
        "__PYTHON_CMD__": json.dumps(python_cmd),
        "__USAGE_CLI_ARGS__": json.dumps(_usage_cli_args()),
        "__CONFIG_PATH__": json.dumps(cfg_path),
        "__PROFILE_ALIAS__": json.dumps((profile_alias or "").strip()),
    }
    for token, value in replacements.items():
        body = body.replace(token, value)
    return body


def cmd_omp_hook_status(args) -> dict:
    config_dir = _resolve_config_dir(getattr(args, "config_dir", None))
    ext_path = config_dir / "extensions" / EXTENSION_NAME
    receipt_path = _receipt_path(config_dir)
    receipt = _read_receipt(receipt_path)
    exists = ext_path.is_file()
    modified = False
    if exists and receipt and receipt.get("sha256"):
        modified = _sha256_text(ext_path.read_text(encoding="utf-8")) != receipt["sha256"]
    return {
        "code": "installed" if exists else "not_installed",
        "installed": exists,
        "modified_by_user": modified,
        "config_dir": str(config_dir),
        "extension_path": str(ext_path),
        "profile": receipt.get("profile") if receipt else None,
        "summary": f"omp usage-guard hook {'installed' if exists else 'not installed'} at {ext_path}",
        "next": "omp-hook remove" if exists else "omp-hook install --config-dir <dir> [--profile <alias>]",
    }


def cmd_omp_hook_install(args) -> dict:
    config_dir = _resolve_config_dir(getattr(args, "config_dir", None))
    ext_path = config_dir / "extensions" / EXTENSION_NAME
    receipt_path = _receipt_path(config_dir)
    existing_receipt = _read_receipt(receipt_path)
    if ext_path.is_file():
        current_hash = _sha256_text(ext_path.read_text(encoding="utf-8"))
        if not existing_receipt or existing_receipt.get("sha256") != current_hash:
            return {
                "ok": False, "code": "modified_by_user",
                "extension_path": str(ext_path),
                "summary": f"{ext_path} already exists and was not written by omp-hook (or was edited); refusing to overwrite",
                "next": "inspect or remove the existing file by hand, then run omp-hook install again",
            }
    profile_alias = getattr(args, "profile", None)
    rendered = _render_extension(profile_alias)
    ext_path.parent.mkdir(parents=True, exist_ok=True)
    ext_path.write_text(rendered, encoding="utf-8")
    receipt = {
        "config_dir": str(config_dir),
        "extension_path": str(ext_path),
        "profile": (profile_alias or "").strip() or None,
        "sha256": _sha256_text(rendered),
    }
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    return {
        "code": "installed",
        "config_dir": str(config_dir),
        "extension_path": str(ext_path),
        "profile": receipt["profile"],
        "summary": f"installed omp usage-guard hook at {ext_path}",
        "next": "restart omp sessions using this profile; toggle with rules options --enforce-hook on [--enforce-prompt-hook on]",
    }


def cmd_omp_hook_remove(args) -> dict:
    config_dir = _resolve_config_dir(getattr(args, "config_dir", None))
    ext_path = config_dir / "extensions" / EXTENSION_NAME
    receipt_path = _receipt_path(config_dir)
    receipt = _read_receipt(receipt_path)
    if not ext_path.is_file():
        if receipt_path.is_file():
            receipt_path.unlink(missing_ok=True)
        return {
            "code": "not_installed",
            "extension_path": str(ext_path),
            "summary": f"no omp usage-guard hook at {ext_path}",
            "next": "omp-hook install to add it",
        }
    current_hash = _sha256_text(ext_path.read_text(encoding="utf-8"))
    if not receipt or receipt.get("sha256") != current_hash:
        return {
            "ok": False, "code": "modified_by_user",
            "extension_path": str(ext_path),
            "summary": f"{ext_path} was modified after install (or has no receipt); refusing to delete",
            "next": "inspect and delete the file manually if you want to remove it",
        }
    ext_path.unlink()
    receipt_path.unlink(missing_ok=True)
    return {
        "code": "removed",
        "config_dir": str(config_dir),
        "extension_path": str(ext_path),
        "summary": f"removed omp usage-guard hook from {ext_path}",
        "next": "restart omp sessions using this profile",
    }
