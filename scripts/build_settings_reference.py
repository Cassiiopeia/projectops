#!/usr/bin/env python3
"""Build the settings table in docs/en/skills.md from scripts/common/settings_table.py (--check: exit 1 if stale)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common.settings_table import all_settings, describe_choices  # noqa: E402

DOC = ROOT / "docs" / "en" / "skills.md"
START, END = "<!-- generated: settings -->", "<!-- /generated: settings -->"


def build_block() -> str:
    def cell(value) -> str:
        if value is None:
            return "-"
        if isinstance(value, bool):
            return "on" if value else "off"
        text = ", ".join(value) if isinstance(value, list) else str(value)
        return text.replace("|", "\\|").replace("<", "&lt;")

    lines = [START, "| Setting | Default | Can be | What it changes |", "|---|---|---|---|"]
    lines += [f"| `{s.key}` | {cell(s.default)} | {cell(describe_choices(s))} | {cell(s.what)} |" for s in all_settings()]
    return "\n".join([*lines, END])


def main() -> int:
    text = DOC.read_text(encoding="utf-8")
    before, _, rest = text.partition(START)
    _, _, after = rest.partition(END)
    updated = before + build_block() + after
    if "--check" in sys.argv:
        if updated != text:
            print("stale: run python3 scripts/build_settings_reference.py", file=sys.stderr)
            return 1
        return 0
    DOC.write_text(updated, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
