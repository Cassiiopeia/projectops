"""Runtime registry: runtime name > adapter (one module per runtime, same Runtime contract)"""
from __future__ import annotations

from typing import Optional

from . import claude_code, paseo
from .base import Runtime

# Order is the preference when no runtime is named: in-process first, then separate sessions
_REGISTERED = (claude_code.RUNTIME, paseo.RUNTIME)
RUNTIMES = {runtime.name: runtime for runtime in _REGISTERED}


def get(name: str) -> Optional[Runtime]:
    return RUNTIMES.get(name)


def names() -> list:
    return list(RUNTIMES)


def detected() -> list:
    """Runtimes usable on this machine, in registry order"""
    return [runtime for runtime in _REGISTERED if runtime.detect()]
