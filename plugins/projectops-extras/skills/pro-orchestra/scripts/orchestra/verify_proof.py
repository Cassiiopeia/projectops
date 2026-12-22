"""What verify asks of the reported files before the lead accepts them"""
from __future__ import annotations

from pathlib import Path
from typing import Union

from . import ledger, proof_files, store
from .refusal import Refusal
from .run_context import RunContext


def check(context: RunContext, task: dict, seen, allowed_identical) -> Union[tuple, Refusal]:
    """(proof for the ledger or None, warnings); files of a task on another machine are not here to look at"""
    result = task.get("result") or {}
    paths = result.get("files") or _from_root(context.run, result.get("paths") or [])
    if task.get("machine") or not paths:
        return None, []
    found = proof_files.examine(paths, task.get("first_claimed_at"))
    if found["missing"]:
        return Refusal("missing_files", {"task_id": task["id"], "files": found["missing"]})
    if found["identical"] and not (allowed_identical or "").strip():
        return Refusal("identical_files", {"task_id": task["id"], "files": found["identical"]})
    seen = (seen or "").strip()
    if not seen:
        # A run opened before --seen existed is told once, then may go on without it
        is_old_run = not store.read_json(Path(context.run) / store.RUN_FILE_NAME, {}).get("proof_seen")
        if not (is_old_run and task.get("seen_told")):
            ledger.change_task(context.run, task["id"], lambda kept, tasks: kept.update(seen_told=True))
            return Refusal("seen_required", {"task_id": task["id"], "files": [entry["name"] for entry in found["files"]] or paths})
    proof = {"seen": seen or None, "files": found["files"]}
    if found["identical"]:
        proof["allowed_identical"] = allowed_identical.strip()
    warnings = [context.texts.text("review.stale", files=", ".join(found["stale"]))] if found["stale"] else []
    return proof, warnings


def _from_root(run, paths: list) -> list:
    """Paths of a report made before full paths were kept: relative to the repo the run was started in"""
    root = store.root_of(run)
    return [str(Path(root, path)) if root else path for path in paths]
