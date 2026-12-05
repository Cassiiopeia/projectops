"""Refusal: a request that ledger or roster declines (a code for the JSON answer, details naming what was wrong)"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Refusal:
    """code is the JSON code; details name what was wrong (task ids, statuses, agent ids)"""
    code: str
    details: dict = field(default_factory=dict)
