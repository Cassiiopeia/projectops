#!/usr/bin/env python3
"""pm_cli: pro-pm skill CLI, project overview over several repos (static work here, judgement in SKILL.md; read-only on GitHub)"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_SCRIPTS_ROOT = _HERE.parents[3] / "scripts"
for _path in (_SCRIPTS_ROOT, _HERE.parent):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from pro_pm.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
