#!/usr/bin/env python3
"""skill_cli: lean-harness meter for skill docs (pro-skill-creator)
measure: size, shouting, forced self-checks, orphan references per skill > table (a meter, never a gate)
rules: the effective thresholds and patterns (harness_rules.json, or --rules FILE)
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_SCRIPTS_ROOT = _HERE.parents[3] / "scripts"
if str(_SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_ROOT))

from common.emit import emit  # noqa: E402

DEFAULT_RULES_PATH = _HERE.parent / "harness_rules.json"
SKILL_FILE_NAME = "SKILL.md"
# Skill folders inside a projectops checkout: core, then plugin skills
SKILL_GLOBS = ("skills/*/SKILL.md", "plugins/*/skills/*/SKILL.md")
# Hit lines listed per skill in details (keeps the output small)
MAX_HITS_PER_SKILL = 30
STATUS_OK = "ok"
STATUS_OVER_TARGET = "over_target"
STATUS_OVER_HARD = "over_hard"


def load_rules(rules_path: str | None) -> dict:
    """Repo rules, then the given file on top (only the keys it sets)"""
    rules = json.loads(DEFAULT_RULES_PATH.read_text(encoding="utf-8"))
    if rules_path:
        rules.update(json.loads(Path(rules_path).expanduser().read_text(encoding="utf-8")))
    return rules


def find_skill_files(root: Path | None, path: Path | None, names: list[str]) -> list[Path]:
    """--path: one skill folder or a folder of skills | otherwise: every skill of the checkout at root"""
    if path:
        files = [path / SKILL_FILE_NAME] if (path / SKILL_FILE_NAME).is_file() else sorted(path.glob(f"*/{SKILL_FILE_NAME}"))
    else:
        files = sorted(file for pattern in SKILL_GLOBS for file in root.glob(pattern))
    if names:
        wanted = {name if name.startswith("pro-") else f"pro-{name}" for name in names} | set(names)
        files = [file for file in files if file.parent.name in wanted]
    return files


def read_description(skill_text: str) -> str:
    """Frontmatter description (quoted or plain, one line)"""
    match = re.search(r"^description:\s*(.+)$", skill_text, re.MULTILINE)
    return match.group(1).strip().strip('"').strip("'") if match else ""


def is_allowed(line: str, allowed: list[dict]) -> bool:
    return any(re.search(item["pattern"], line) for item in allowed)


def scan_hits(skill_folder: Path, rules: dict) -> tuple[list[str], list[str]]:
    """Shouted and forced lines in every .md of the skill, outside code fences and allowed patterns > (shouts, forced)"""
    shout_pattern = re.compile(rules["shout_pattern"])
    forced_pattern = re.compile(rules["forced_pattern"])
    shouts: list[str] = []
    forced: list[str] = []
    for doc in sorted(skill_folder.rglob("*.md")):
        if doc.name in rules.get("skip_files", []):
            continue
        is_in_fence = False
        for number, line in enumerate(doc.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if line.lstrip().startswith("```"):
                is_in_fence = not is_in_fence
                continue
            if is_in_fence or is_allowed(line, rules.get("allowed", [])):
                continue
            where = f"{doc.relative_to(skill_folder.parent)}:{number}: {line.strip()[:120]}"
            if shout_pattern.search(line):
                shouts.append(where)
            if forced_pattern.search(line):
                forced.append(where)
    return shouts, forced


def find_orphan_references(skill_folder: Path) -> list[str]:
    """references/*.md that no other doc of the skill names (the agent can never reach them)"""
    references = sorted((skill_folder / "references").glob("*.md")) if (skill_folder / "references").is_dir() else []
    texts = {doc: doc.read_text(encoding="utf-8", errors="replace") for doc in skill_folder.rglob("*.md")}
    return [reference.name for reference in references
            if not any(reference.name in text for doc, text in texts.items() if doc != reference)]


def size_status(chars: int, lines: int, rules: dict) -> str:
    if chars > rules["skill_md_hard_chars"] or lines > rules["skill_md_max_lines"]:
        return STATUS_OVER_HARD
    return STATUS_OVER_TARGET if chars > rules["skill_md_target_chars"] else STATUS_OK


def measure_skill(skill_file: Path, rules: dict, with_details: bool) -> dict:
    text = skill_file.read_text(encoding="utf-8", errors="replace")
    chars, lines = len(text), text.count("\n") + 1
    description = read_description(text)
    shouts, forced = scan_hits(skill_file.parent, rules)
    orphans = find_orphan_references(skill_file.parent)
    row = {
        "skill": skill_file.parent.name,
        "chars": chars,
        "tokens": chars // rules["chars_per_token"],
        "lines": lines,
        "status": size_status(chars, lines, rules),
        "description_chars": len(description),
        "is_description_long": len(description) > rules["description_max_chars"],
        "shouts": len(shouts),
        "forced": len(forced),
        "orphans": orphans,
    }
    if with_details:
        row["hits"] = (shouts + forced)[:MAX_HITS_PER_SKILL]
    return row


def git_root() -> Path | None:
    try:
        output = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, errors="replace", check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return Path(output.stdout.strip())


def cmd_measure(args) -> int:
    rules = load_rules(args.rules)
    path = Path(args.path).expanduser().resolve() if args.path else None
    root = Path(args.root).expanduser().resolve() if args.root else git_root()
    if path is None and root is None:
        return emit({"ok": False, "code": "no_root", "summary": "Not inside a git checkout.",
                     "next": "pass --root <checkout> or --path <skill folder>"})
    skill_files = find_skill_files(root, path, args.skill or [])
    if not skill_files:
        return emit({"ok": False, "code": "no_skills", "summary": "No SKILL.md found there.",
                     "next": "check --root / --path / --skill"})
    with_details = args.details or len(skill_files) == 1
    rows = [measure_skill(file, rules, with_details) for file in skill_files]
    rows.sort(key=lambda row: (-row["chars"]))
    over_target = [row["skill"] for row in rows if row["status"] != STATUS_OK]
    needs_look = [row["skill"] for row in rows if row["shouts"] or row["forced"] or row["orphans"] or row["is_description_long"]]
    return emit({
        "summary": (f"{len(rows)} skills: {len(over_target)} over the size target, "
                    f"{sum(row['shouts'] for row in rows)} shouted lines, {sum(row['forced'] for row in rows)} forced lines, "
                    f"{sum(len(row['orphans']) for row in rows)} orphan references."),
        "next": ("judge each hit (harness_guide.md): fix it, or add a pattern with its reason to the rules 'allowed' list"
                 if needs_look or over_target else None),
        "over_target": over_target,
        "needs_look": needs_look,
        "rows": rows,
    })


def cmd_rules(args) -> int:
    rules = load_rules(args.rules)
    return emit({"summary": f"Rules from {args.rules or DEFAULT_RULES_PATH.name}.", "rules": rules})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="skill_cli", description="pro-skill-creator lean-harness meter")
    sub = parser.add_subparsers(dest="command", required=True)
    measure = sub.add_parser("measure", help="Size, shouting, forced checks and orphan references per skill")
    measure.add_argument("--root", help="checkout with skills/ (default: git root of the current folder)")
    measure.add_argument("--path", help="one skill folder, or a folder of skill folders")
    measure.add_argument("--skill", nargs="*", help="only these skills (pro-x or x)")
    measure.add_argument("--details", action="store_true", help="list hit lines (on by default for one skill)")
    measure.add_argument("--rules", help="JSON file whose keys override harness_rules.json")
    measure.set_defaults(func=cmd_measure)
    rules = sub.add_parser("rules", help="Show the effective rules")
    rules.add_argument("--rules", help="JSON file whose keys override harness_rules.json")
    rules.set_defaults(func=cmd_rules)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
