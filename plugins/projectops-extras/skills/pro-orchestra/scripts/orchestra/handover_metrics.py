"""Metrics events of a lead handover: a new handover (usage handoff or self-refresh) and the end of a pause (resume)"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import metrics
from .runtimes.base import Runtime


def record_handover(run: Path, is_refresh: bool, trigger: str, action: str, successor_profile: Optional[str],
                    model: Optional[str], runtime: Optional[Runtime]) -> None:
    """refresh when the lead restarts on its own profile because its context is large, else handoff; profile is the successor's"""
    metrics.record_run_event(run, metrics.EVENT_REFRESH if is_refresh else metrics.EVENT_HANDOFF, trigger=trigger, action=action,
                             profile=successor_profile, model=model, runtime=runtime.name if runtime else None)


def record_resume(run: Path, ended_by: str) -> None:
    """A save point or handover pause ended: ended_by is lead_check (it continued) or lead_resume"""
    metrics.record_run_event(run, metrics.EVENT_RESUME, ended_by=ended_by)
