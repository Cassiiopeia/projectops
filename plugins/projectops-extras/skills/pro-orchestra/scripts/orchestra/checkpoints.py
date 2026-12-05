"""Checkpoint folders: runs/<id>/checkpoints/<task-id>/ holds the partial results of a long job
claim creates the folder; a task that is taken over keeps what the lost worker saved there
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Union

from .refusal import Refusal

CHECKPOINTS_FOLDER_NAME = "checkpoints"
# Letters, digits, underscore and hyphen only: no separator, no dot (so no "..")
SAFE_TASK_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


def checkpoint_dir(run: Path, task_id: str) -> Path:
    """<run>/checkpoints/<task-id> (not created here); a task id that could leave the folder raises ValueError"""
    if not isinstance(task_id, str) or not SAFE_TASK_ID_PATTERN.fullmatch(task_id):
        raise ValueError(f"task id is not safe as a folder name: {task_id!r}")
    return Path(run) / CHECKPOINTS_FOLDER_NAME / task_id


def ensure_checkpoint_dir(run: Path, task_id: str) -> Union[Path, Refusal]:
    """Create the task's checkpoint folder (kept as it is when it exists); an unsafe task id is refused"""
    try:
        folder = checkpoint_dir(run, task_id)
    except ValueError:
        return Refusal("bad_task_id", {"task_id": str(task_id)})
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def checkpoint_reference(task_id: str) -> str:
    """The checkpoint entry of a resume record, relative to the run folder: checkpoints/<task-id>/"""
    return f"{CHECKPOINTS_FOLDER_NAME}/{task_id}/"
