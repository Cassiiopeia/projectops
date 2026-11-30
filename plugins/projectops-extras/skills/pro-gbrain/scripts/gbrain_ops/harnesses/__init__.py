"""Harness registry: official harnesses run `gbrain setup`; bridges wire what GBrain does not support yet.
A new harness = one adapter (base.HarnessAdapter) added to ADAPTERS; --harness choices and doctor read this list."""
from __future__ import annotations

from .base import HarnessAdapter, OfficialHarness
from .omp import OmpHarness
from .support import official_support

ADAPTERS: dict[str, HarnessAdapter] = {adapter.name: adapter for adapter in (
    OfficialHarness("claude-code", "Claude Code"),
    OfficialHarness("codex", "Codex"),
    OmpHarness(),
)}


def names() -> tuple[str, ...]:
    return tuple(ADAPTERS)


def get(name: str) -> HarnessAdapter:
    return ADAPTERS[name]


__all__ = ["ADAPTERS", "HarnessAdapter", "get", "names", "official_support"]
