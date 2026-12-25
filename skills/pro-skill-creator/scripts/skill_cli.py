#!/usr/bin/env python3
"""skill_cli: lean-harness meter for skill docs (pro-skill-creator)
measure: size, shouting, forced self-checks, orphan references per skill > table (a meter, never a gate)
check: the same meter as a gate for CI (hard limit, allow list, broken links fail | target, growth, depth warn)
install-ci: write a GitHub workflow that runs check in another repo with skills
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
from common.json_arguments import PipeSafeArgumentParser  # noqa: E402

DEFAULT_RULES_PATH = _HERE.parent / "harness_rules.json"
SKILL_FILE_NAME = "SKILL.md"
# Skill folders inside a projectops checkout: core, then plugin skills
SKILL_GLOBS = ("skills/*/SKILL.md", "plugins/*/skills/*/SKILL.md")
# Accepted oversize skills of a repo, and the workflow install-ci writes
ALLOW_FILE_NAME = "skill-size.allow"
CI_FILE_NAME = "skill-size-check.yaml"
REFERENCE_LINK = re.compile(r"`((?:\.\./)*(?:[a-z0-9_.-]+/)*references/[a-z0-9_-]+\.md)`")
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


def git_output(root: Path, *arguments: str) -> str | None:
    """git in the given checkout > stdout, or None when git or the ref is missing"""
    try:
        return subprocess.run(["git", "-C", str(root), *arguments], capture_output=True, encoding="utf-8",
                              errors="replace", check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def parse_allow_list(text: str) -> dict[str, int]:
    """Lines "skill characters" (# comments) > the accepted size of each skill that is over the hard limit"""
    entries = {}
    for line in text.splitlines():
        parts = line.split("#")[0].split()
        if len(parts) == 2 and parts[1].isdigit():
            entries[parts[0]] = int(parts[1])
    return entries


def find_broken_links(skill_folder: Path) -> list[str]:
    """Backticked references/*.md paths that resolve neither from the doc nor from the skill folder"""
    broken = []
    for doc in sorted(skill_folder.rglob("*.md")):
        for match in REFERENCE_LINK.finditer(doc.read_text(encoding="utf-8", errors="replace")):
            target = match.group(1)
            if not ((doc.parent / target).exists() or (skill_folder / target).exists()):
                broken.append(f"{doc.relative_to(skill_folder.parent).as_posix()}: {target}")
    return broken


def find_deep_references(skill_folder: Path) -> list[str]:
    """references/*.md reachable only through another reference (more than one level from SKILL.md)"""
    main = (skill_folder / SKILL_FILE_NAME).read_text(encoding="utf-8", errors="replace")
    references = sorted((skill_folder / "references").glob("*.md")) if (skill_folder / "references").is_dir() else []
    return [f"{skill_folder.name}/references/{reference.name}" for reference in references if reference.name not in main]


def size_before(root: Path, base: str, skill_file: Path) -> int | None:
    """Characters of this SKILL.md at the base ref, None for a new skill"""
    text = git_output(root, "show", f"{base}:{skill_file.relative_to(root).as_posix()}")
    return None if text is None else len(text)


def check_skills(root: Path, rules: dict, base: str | None) -> dict:
    """Measure every skill against the limits and the base ref > rows, failures, warnings, changed skills"""
    allow_path = root / ALLOW_FILE_NAME
    allowed = parse_allow_list(allow_path.read_text(encoding="utf-8")) if allow_path.is_file() else {}
    failures: list[str] = []
    warnings: list[str] = []
    changed: list[str] = []
    rows = []
    for skill_file in find_skill_files(root, None, []):
        row = measure_skill(skill_file, rules, False)
        name, chars = row["skill"], row["chars"]
        before = size_before(root, base, skill_file) if base else None
        row["growth_chars"] = None if before is None else chars - before
        # Hard limit, unless the allow list accepts this exact size or more
        if row["status"] == STATUS_OVER_HARD and chars > allowed.get(name, 0):
            failures.append(f"{name}: {chars} chars, {row['lines']} lines is over the hard limit; move detail into references/")
        elif row["status"] == STATUS_OVER_TARGET:
            warnings.append(f"{name}: {chars} chars is over the {rules['skill_md_target_chars']} target")
        if row["is_description_long"]:
            failures.append(f"{name}: description is {row['description_chars']} chars (limit {rules['description_max_chars']})")
        failures += [f"broken link {link}" for link in find_broken_links(skill_file.parent)]
        warnings += [f"reference deeper than one level: {path}" for path in find_deep_references(skill_file.parent)]
        if before and chars - before >= rules["growth_warn_chars"]:
            warnings.append(f"{name}: grew {chars - before} chars since {base}")
        if base and git_output(root, "diff", "--quiet", base, "--", str(skill_file.parent)) is None:
            changed.append(name)
        rows.append(row)
    # The allow list only shrinks: no new entry and no raised number since the base ref
    base_text = git_output(root, "show", f"{base}:{ALLOW_FILE_NAME}") if base else None
    if base_text is not None:
        base_allowed = parse_allow_list(base_text)
        failures += [f"{ALLOW_FILE_NAME}: {name} was added or raised; the list only shrinks"
                     for name, size in allowed.items() if size > base_allowed.get(name, 0)]
    by_name = {row["skill"]: row for row in rows}
    warnings += [f"{ALLOW_FILE_NAME}: {name} is no longer over the hard limit; remove the line"
                 for name in allowed if by_name.get(name, {}).get("status") != STATUS_OVER_HARD]
    rows.sort(key=lambda row: -row["chars"])
    return {"rows": rows, "failures": failures, "warnings": warnings, "changed": changed}


def cmd_check(args) -> int:
    rules = load_rules(args.rules)
    root = Path(args.root).expanduser().resolve() if args.root else git_root()
    if root is None or not find_skill_files(root, None, []):
        return emit({"ok": False, "code": "no_skills", "summary": "No SKILL.md found there.",
                     "next": "pass --repo <checkout with skills/>"})
    # Base: the given ref, else the latest release tag reachable from HEAD (needs a full clone in CI)
    base = args.base or (git_output(root, "describe", "--tags", "--abbrev=0", "HEAD^") or "").strip() or None
    result = check_skills(root, rules, base)
    review = (f"writing quality is not measured: run pro-skill-creator review once on {', '.join(result['changed'])}"
              if result["changed"] else None)
    emit({"ok": not result["failures"], "code": "ok" if not result["failures"] else "skill_check_failed",
          "summary": f"{len(result['rows'])} skills against {base or 'no base ref'}: "
                     f"{len(result['failures'])} failures, {len(result['warnings'])} warnings.",
          "next": review, "failures": result["failures"], "warnings": result["warnings"],
          "rows": [{key: row[key] for key in ("skill", "chars", "tokens", "lines", "status", "growth_chars")}
                   for row in result["rows"]]})
    return 1 if result["failures"] else 0


def cmd_install_ci(args) -> int:
    root = Path(args.root).expanduser().resolve() if args.root else git_root()
    if root is None:
        return emit({"ok": False, "code": "no_root", "summary": "Not inside a git checkout.", "next": "pass --repo <path>"})
    target = root / ".github" / "workflows" / CI_FILE_NAME
    if target.exists() and not args.force:
        return emit({"ok": False, "code": "exists", "summary": f"{target} already exists.", "next": "add --force to replace it"})
    version = json.loads((_HERE.parents[3] / "package.json").read_text(encoding="utf-8"))["version"] \
        if (_HERE.parents[3] / "package.json").is_file() else _HERE.parents[3].name
    template = (_HERE.parents[1] / "templates" / CI_FILE_NAME).read_text(encoding="utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(template.replace("__PROJECTOPS_TAG__", f"v{version}"), encoding="utf-8")
    return emit({"ok": True, "code": "ok", "summary": f"Wrote {target} (pinned to v{version}).",
                 "next": "run check --repo <path> once, then commit the workflow"})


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
    parser = PipeSafeArgumentParser(prog="skill_cli", description="pro-skill-creator lean-harness meter")
    sub = parser.add_subparsers(dest="command", required=True)
    measure = sub.add_parser("measure", help="Size, shouting, forced checks and orphan references per skill")
    measure.add_argument("--root", "--repo", dest="root", help="checkout with skills/ (default: git root of the current folder)")
    measure.add_argument("--path", help="one skill folder, or a folder of skill folders")
    measure.add_argument("--skill", nargs="*", help="only these skills (pro-x or x)")
    measure.add_argument("--details", action="store_true", help="list hit lines (on by default for one skill)")
    measure.add_argument("--rules", help="JSON file whose keys override harness_rules.json")
    measure.set_defaults(func=cmd_measure)
    check = sub.add_parser("check", help="CI gate: fails on hard limit, allow list growth, long description, broken link")
    check.add_argument("--root", "--repo", dest="root", help="checkout with skills/ (default: git root)")
    check.add_argument("--base", help="ref to compare growth and the allow list with (default: latest tag)")
    check.add_argument("--rules", help="JSON file whose keys override harness_rules.json")
    check.set_defaults(func=cmd_check)
    install = sub.add_parser("install-ci", help="Write the GitHub workflow that runs check")
    install.add_argument("--root", "--repo", dest="root", help="target checkout (default: git root)")
    install.add_argument("--force", action="store_true", help="replace an existing workflow")
    install.set_defaults(func=cmd_install_ci)
    rules = sub.add_parser("rules", help="Show the effective rules")
    rules.add_argument("--rules", help="JSON file whose keys override harness_rules.json")
    rules.set_defaults(func=cmd_rules)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
