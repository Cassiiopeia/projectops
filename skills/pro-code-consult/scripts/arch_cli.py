#!/usr/bin/env python3
"""arch_cli: pro-code-consult fact-collection CLI — the agent judges; output is always JSON (ok, code, summary, next)

Does not use scripts/common (standard library only, runs from the skill folder alone).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from arch import (assets, cochange, copies, deps, detect, diff_review, installer, ledger, personal_style,  # noqa: E402
                  rule_documents, scan)
from arch.json_arguments import (BadArgumentsExit, JsonArgumentParser, bad_args_response, render_fields,  # noqa: E402
                                 split_output_options)

# Default max items per category list (the full count stays in truncated)
DEFAULT_LIST_LIMIT = 50
# Default list size for wide-view commands (cochange, copies) (target ~4KB of output for the agent)
WIDE_VIEW_LIST_LIMIT = 10


# --field / --fields of this run (set by main, read by emit)
_output_fields = None


def emit(payload: dict) -> int:
    payload.setdefault("ok", True)
    payload.setdefault("code", "ok" if payload["ok"] else "error")
    payload.setdefault("summary", None)
    payload.setdefault("next", None)
    # Non-UTF-8 console (Windows cp1252, etc.) > \u escapes (avoid crashing on non-ASCII paths)
    is_utf8_stdout = (getattr(sys.stdout, "encoding", "") or "").lower().replace("-", "") == "utf8"
    if _output_fields is not None and payload["ok"]:
        text, is_found = render_fields(payload, _output_fields)
        if not is_utf8_stdout:
            text = text.encode("ascii", "backslashreplace").decode("ascii")
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
        return 0 if is_found else 1
    sys.stdout.write(json.dumps(payload, ensure_ascii=not is_utf8_stdout) + "\n")
    sys.stdout.flush()
    return 0 if payload["ok"] else 1


def _project_root(raw: str) -> Path | None:
    path = Path(raw).expanduser().resolve()
    return path if path.is_dir() else None


# Subcommands: check path > call module > next hint

def cmd_detect(args, root):
    return {**detect.detect_project(root), "next": f"scan {root}"}


def cmd_scan(args, root):
    result = scan.scan_project(root, args.limit, args.all, args.only, args.category)
    if args.record:
        rule_counts = {r["id"]: r.get("violations", 0) for r in ledger.check_rules(root)["rules"]}
        result["recorded"] = str(scan.record_metrics(root, result["counts"], rule_counts))
    summary_text = result.pop("summary_text")
    return {**result, "summary": summary_text,
            "next": f"Open the source in review_order order (references/facts.md) · assets {root} · deps {root} · rule-docs {root}"}


def cmd_assets(args, root):
    return {**assets.scan_assets(root, args.limit), "next": f"deps {root}"}


def cmd_deps(args, root):
    return {**deps.analyze_dependencies(root, args.limit, args.all),
            "next": f"Check the overall picture with layer_edges, then open the violating source (references/facts.md) · rule-docs {root}"}


def cmd_diff(args, root):
    result = diff_review.review_diff(root, args.base, args.limit)
    if result.get("ok") is False:
        return result
    if ledger.load_rules(root):
        check = ledger.check_rules(root)
        result["ledger_new_violations"] = [{"rule": r["id"], **n} for r in check["rules"] for n in r.get("new", [])]
    rules = personal_style.comment_rules(root)["rules"]
    if rules:
        result["personal_comment_rules"] = rules
        return {**result, "next": "Judge new comments by personal_comment_rules first, then the file and the repo style; "
                                  "show the fix list and fix after approval (references/check.md)"}
    return {**result, "next": "Show the fix list to the user and fix after approval (references/check.md)"}


def cmd_comment_rules(args, root):
    found = personal_style.comment_rules(root)
    if found["config_unreadable"]:
        return {"ok": False, "code": "config_unreadable", "summary": "config.json is not valid JSON: personal comment rules not read",
                "next": "Tell the user in one line and continue with the repo comment style"}
    count = len(found["rules"])
    return {**found, "order": personal_style.STYLE_ORDER, "save_command": personal_style.SAVE_COMMAND,
            "summary": f"{count} personal comment rules for {found['project']}" if count
            else "No personal comment rules: the repo comment style holds",
            "next": "Apply them to every new comment before showing it (references/check.md)" if count else "Write new comments like the surrounding file and scan comment_style (conventions 7.2)"}


def cmd_cochange(args, root):
    return cochange.analyze_cochange(root, args.target or [], args.commits, args.min_together, args.limit, args.out)


def cmd_copies(args, root):
    if not (args.name or args.value or args.file):
        return {"ok": False, "code": "bad_args", "summary": "copies needs --name, --value or --file",
                "next": f"copies {root} --name <identifier>"}
    return copies.find_copies(root, args.name or [], args.value or [], args.file or [], args.limit, args.out)


def cmd_rule_docs(args, root):
    return {**rule_documents.inspect_rule_documents(root), "next": "Judge contradictions by reading the source documents (references/audit.md)"}


def cmd_ledger(args, root):
    if args.action == "check":
        result = ledger.check_rules(root)
        verdict = "fail" if result["failing_rules"] else "pass"
        return {**result, "verdict": verdict, "summary": f"{len(result['rules'])} rules, {result['failing_rules']} failing",
                "next": f"ledger {root} tighten (clean up fixed entries)" if verdict == "fail" else None}
    if args.action == "freeze":
        if not args.rule:
            return {"ok": False, "code": "bad_args", "summary": "freeze needs --rule ID",
                    "next": f"ledger {root} freeze --rule <id>"}
        return ledger.freeze_rule(root, args.rule)
    return {**ledger.tighten_rules(root), "next": f"ledger {root} check"}


def cmd_conventions(args, root):
    stacks = args.stack or []
    if args.action == "check":
        return {**installer.check_installed(root, stacks), "next": None}
    return installer.install_documents(root, stacks, args.force)


def cmd_install_tests(args, root):
    return installer.install_rule_test(root, args.stack, args.module, args.force)


def cmd_get_output_path(args, root):
    return {**installer.audit_output_path(root, args.title), "next": "Report format: references/report-template.md"}


def build_parser() -> JsonArgumentParser:
    parser = JsonArgumentParser(prog="arch_cli", description="pro-code-consult fact-gathering CLI")
    sub = parser.add_subparsers(dest="command", parser_class=JsonArgumentParser)

    def add(name, handler, help_text, has_limit=False, default_path=None):
        command = sub.add_parser(name, help=help_text)
        command.add_argument("path", help="Target project root", **({"nargs": "?", "default": default_path} if default_path else {}))
        if has_limit:
            command.add_argument("--limit", type=int, default=DEFAULT_LIST_LIMIT, help="Maximum list size per category")
        command.set_defaults(handler=handler)
        return command

    add("detect", cmd_detect, "Stacks, rule documents and prior material to pick up")
    scan_command = add("scan", cmd_scan, "Smell facts for code the repo owns", has_limit=True)
    scan_command.add_argument("--record", action="store_true", help="Append a one-line summary to docs/architecture/metrics.jsonl")
    scan_command.add_argument("--all", action="store_true", help="Also include tool installs, generated files and third-party libraries (origin tag)")
    scan_command.add_argument("--only", action="append", metavar="PREFIX", help="Only under this path (repeatable), for sub-agents")
    scan_command.add_argument("--category", action="append", choices=scan.PER_FILE_CATEGORIES + scan.CROSS_FILE_CATEGORIES,
                              help="Output only this category (repeatable)")
    add("assets", cmd_assets, "Image and font copies, and same name with different content", has_limit=True)
    add("deps", cmd_deps, "Reverse layer imports, direct cross-module repository use, Gradle module cycles", has_limit=True).add_argument(
        "--all", action="store_true", help="Also include tool installs, generated files and third-party libraries")
    add("diff", cmd_diff, "Check only the diff", has_limit=True, default_path=".").add_argument(
        "--base", default="HEAD", help="Base commit to compare against (default HEAD: uncommitted changes)")
    cochange_command = add("cochange", cmd_cochange, "Files that change together in git history (partners, clusters, hidden coupling)")
    cochange_command.add_argument("--target", action="append", metavar="FILE", help="File to find partners for (repeatable)")
    cochange_command.add_argument("--commits", type=int, default=cochange.DEFAULT_COMMIT_COUNT, help="Commits to read")
    cochange_command.add_argument("--min-together", type=int, default=cochange.DEFAULT_MINIMUM_TOGETHER,
                                  help="Minimum times changed together")
    copies_command = add("copies", cmd_copies, "Every copy of a name, value or file across code, native, web, config, docs, assets")
    copies_command.add_argument("--name", action="append", help="Identifier (word boundary, repeatable)")
    copies_command.add_argument("--value", action="append", help="Exact string or number (repeatable)")
    copies_command.add_argument("--file", action="append", help="File path relative to the root: same content or same name")
    for command in (cochange_command, copies_command):
        command.add_argument("--limit", type=int, default=WIDE_VIEW_LIST_LIMIT, help="Maximum list size")
        command.add_argument("--out", help="Also write the full result here (outside the repo only)")
    add("comment-rules", cmd_comment_rules, "The user's own comment rules (orchestra style, ids comment-*) and the order they apply in")
    add("rule-docs", cmd_rule_docs, "Missing paths and prose-comment inducing text in rule documents")
    ledger_command = add("ledger", cmd_ledger, "Freeze list check, first freeze and cleanup")
    ledger_command.add_argument("action", nargs="?", default="check", choices=["check", "freeze", "tighten"])
    ledger_command.add_argument("--rule", help="Rule id to freeze")
    conventions_command = add("conventions", cmd_conventions, "Install the canonical conventions or check their status")
    conventions_command.add_argument("action", choices=["install", "check"])
    conventions_command.add_argument("--stack", action="append", choices=installer.STACKS, help="Also the stack document (repeatable)")
    conventions_command.add_argument("--force", action="store_true", help="Overwrite the existing install (only when the user asks)")
    tests_command = add("install-tests", cmd_install_tests, "Install the rule test template")
    tests_command.add_argument("--stack", required=True, choices=installer.STACKS)
    tests_command.add_argument("--module", default=".", help="Module folder relative to the repo root (e.g. app)")
    tests_command.add_argument("--force", action="store_true", help="Overwrite the existing file (only when the user asks)")
    add("get-output-path", cmd_get_output_path, "Audit report path").add_argument("--title", required=True)
    return parser


def main(argv=None) -> int:
    global _output_fields
    argv, _output_fields = split_output_options(list(sys.argv[1:] if argv is None else argv))
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except BadArgumentsExit as error:
        return emit(bad_args_response(error))
    if not getattr(args, "handler", None):
        return emit({"ok": False, "code": "bad_args", "summary": "No subcommand given", "next": "`arch_cli.py --help`"})
    root = _project_root(args.path)
    if root is None:
        return emit({"ok": False, "code": "path_not_found", "summary": f"Not a directory: {args.path}",
                     "next": "Pass the target project root path"})
    try:
        return emit(args.handler(args, root))
    except Exception as error:  # noqa: BLE001 — any failure becomes JSON
        return emit({"ok": False, "code": "handler_error", "summary": f"{type(error).__name__}: {error}",
                     "next": "Check the input and run again. If it keeps failing, report the error to the user"})


if __name__ == "__main__":
    sys.exit(main())
