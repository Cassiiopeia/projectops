"""Checkpoint folders: runs/<id>/checkpoints/<task-id>/ holds the partial results of a long job
claim creates the folder; a task that is taken over keeps what the lost worker saved there
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from .refusal import Refusal

CHECKPOINTS_FOLDER_NAME = "checkpoints"
# Letters, digits, underscore and hyphen only: no separator, no dot (so no "..")
SAFE_TASK_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


def checkpoint_dir(run: Path, task_id: str) -> Path:
    """<run>/checkpoints/<task-id> (not created here); a task id that could leave the folder raises ValueError"""
    if not isinstance(task_id, str) or not SAFE_TASK_ID_PATTERN.fullmatch(task_id):
        raise ValueError(f"task id is not safe as a folder name: {task_id!r}")
    return Path(run) / CHECKPOINTS_FOLDER_NAME / task_id


def unsafe_task_id_refusal(task_id: str) -> Optional[Refusal]:
    """bad_task_id when the id could not name a checkpoint folder (checked before anything is written), else None"""
    try:
        checkpoint_dir(Path("."), task_id)
    except ValueError:
        return Refusal("bad_task_id", {"task_id": str(task_id)})
    return None


def create_checkpoint_dir(run: Path, task_id: str) -> Optional[str]:
    """Create the task's checkpoint folder (kept as it is when it exists): None when the folder is there, else why it is not
    The id must have passed unsafe_task_id_refusal
    """
    try:
        checkpoint_dir(run, task_id).mkdir(parents=True, exist_ok=True)
    except OSError as error:
        return f"{type(error).__name__}: {error.strerror or error}"
    return None


def checkpoint_reference(task_id: str) -> str:
    """The checkpoint entry of a resume record, relative to the run folder: checkpoints/<task-id>/"""
    return f"{CHECKPOINTS_FOLDER_NAME}/{task_id}/"
