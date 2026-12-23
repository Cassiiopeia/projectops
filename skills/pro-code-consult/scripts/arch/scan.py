"""scan: smell facts about the code the repo owns > lists per category + judgment hints (no verdicts)

Production and test are counted separately. Tooling, generated output and external libraries only get counts and reasons under excluded.
Sorting, tallies and reading order live in scan_report.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from . import code_smells, comment_style, naming_smells, scan_report, structure_smells
from .origins import SourceInventory
from .source_files import classify_lines, comment_blocks

# File line limit (300 = consider splitting — conventions §3.3; the must-split 500 is scan_report.MUST_SPLIT_LINES)
REVIEW_SPLIT_LINES = 300
# Test/mock code mixed into production (folder name in the path or file name)
TEST_CODE_DIRECTORY_NAMES = {"test", "tests", "mock", "mocks", "dummy", "fixture", "fixtures", "sample", "samples"}
TEST_CODE_FILE_PATTERN = re.compile(r"^(?:Test|Mock|Dummy|Fake)\w*(?:Controller|Service|Api|Router|Resource)\.\w+$|^(?:mock|dummy|fake)_\w+\.py$")
# "Mock" also starts product names (MockExamService): test code only when the file it stands in for exists (MockPaymentService > PaymentService)
MOCK_NAME_PATTERN = re.compile(r"^Mock(?P<real_name>[A-Z]\w*\.\w+)$")
# Spring class limited to non-production profiles: @Profile("!prod"), @Profile({"dev", "local"})
PROFILE_ANNOTATION_PATTERN = re.compile(r"^@Profile\(([^)]*)\)", re.MULTILINE)
NON_PRODUCTION_PROFILES = {"!prod", "!production", "test", "dev", "local"}
DECLARATION_ONLY_PATTERN = re.compile(r"\binterface\s+\w+|\babstract\s+class\b|\bdeclare\s+module\b")

PER_FILE_CATEGORIES = scan_report.PER_FILE_CATEGORIES
CROSS_FILE_CATEGORIES = scan_report.CROSS_FILE_CATEGORIES


def scan_project(root: Path, limit: int, is_including_all: bool = False,
                 only_prefixes: list | None = None, categories: list | None = None) -> dict:
    inventory = SourceInventory(root, is_including_all)
    findings = {category: [] for category in PER_FILE_CATEGORIES}
    cross_file_inputs, files_by_origin, files_by_language = [], {}, {}
    style = comment_style.CommentStyleCollector()

    # Collect per file (path filter applied during collection — so a sub-agent gets only that folder's facts)
    for relative, language, text, origin in inventory.files:
        if only_prefixes and not any(relative.startswith(p.rstrip("/") + "/") or relative == p for p in only_prefixes):
            continue
        files_by_origin[origin] = files_by_origin.get(origin, 0) + 1
        files_by_language[language] = files_by_language.get(language, 0) + 1
        code_lines = _collect_file(relative, language, text, origin, findings, style)
        if origin != "test":
            cross_file_inputs.append((relative, language, code_lines))

    findings["test_code_in_production"] = _without_product_names(findings["test_code_in_production"], inventory)

    # Cross-file smells (production only — direct calls and constants in tests are often fine)
    bypassed, unwrapped = structure_smells.direct_call_findings(cross_file_inputs, limit)
    cross_file = {"bypassed_components": bypassed, "common_call_candidates": unwrapped,
                  "duplicate_constants": structure_smells.duplicate_constant_findings(cross_file_inputs)}

    report = scan_report.build_report(findings, cross_file, limit, categories)
    return {
        "root": str(root),
        "files_scanned": sum(files_by_origin.values()),
        "files_by_origin": files_by_origin,
        "files_by_language": files_by_language,
        "not_analyzed_languages": inventory.not_analyzed_languages,
        "excluded": inventory.excluded_summary(),
        "owned_tooling": inventory.owned_tooling,
        **report,
        "comment_style": style.profile(),
        "summary_text": scan_report.summary_text(files_by_origin, report["counts"], report["test_counts"],
                                                 inventory.excluded_summary(), inventory.not_analyzed_languages),
    }


def record_metrics(root: Path, summary: dict, rule_counts: dict) -> Path:
    """Append one line to docs/architecture/metrics.jsonl (for trend comparison)"""
    path = root / "docs" / "architecture" / "metrics.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    line = {"date": date.today().isoformat(), "summary": summary, "rules": rule_counts}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    return path


def _collect_file(relative: str, language: str, text: str, origin: str, findings: dict,
                  style: comment_style.CommentStyleCollector) -> list:
    """Add one file's smells to findings and return its code lines [(number, line)] for cross-file checks"""
    tag = {} if origin == "production" else {"origin": origin}  # only test goes to test_counts (scan_report)
    classified = classify_lines(text, language)
    lines = text.splitlines()
    comment_lines = sum(1 for _, kind, _ in classified if kind == "comment")
    code_line_count = sum(1 for _, kind, _ in classified if kind == "code")

    # Size, comment ratio, long functions
    if len(classified) > REVIEW_SPLIT_LINES:
        findings["long_files"].append({"path": relative, "lines": len(classified), **tag})
    if code_line_count and comment_lines > code_line_count:
        extra = {"is_declaration_only": True} if DECLARATION_ONLY_PATTERN.search(text) or relative.endswith(".d.ts") else {}
        findings["comment_heavy_files"].append(
            {"path": relative, "comment_lines": comment_lines, "code_lines": code_line_count, **extra, **tag})
    for function in structure_smells.long_functions(text, language):
        findings["long_functions"].append({"path": relative, **function, **tag})

    # Comment blocks: commented-out code separately, licenses skipped, the rest as long blocks tagged with kind
    blocks = comment_blocks(classified)
    if origin == "production":
        style.add(language, blocks)
    for start, length, contents in blocks:
        block_kind = code_smells.comment_block_kind(start, contents)
        if block_kind == "commented_code":
            findings["commented_out_code"].append({"path": relative, "line": start, "length": length, **tag})
        elif block_kind != "license" and length >= code_smells.LONG_COMMENT_BLOCK_LINES:
            findings["long_comment_blocks"].append({"path": relative, "line": start, "length": length,
                                                    "kind": block_kind, **tag})

    # Per line: comment wording, names, tokens, URLs
    contract = naming_smells.contract_reason(relative, text)
    embedded_numbers = code_smells.embedded_text_lines(text, language)
    code_lines = []
    for number, kind, content in classified:
        if content:
            for phrase_kind in code_smells.comment_phrase_findings(content):
                findings[f"{phrase_kind}_comments"].append({"path": relative, "line": number, "text": content[:160], **tag})
        if kind != "code":
            continue
        line = lines[number - 1]
        code_lines.append((number, line))
        if number in embedded_numbers:
            continue
        _collect_names(relative, language, line, number, lines, contract, findings, tag)
        for token_kind in code_smells.hardcoded_tokens_in_line(line, language, relative):
            findings["hardcoded_tokens"].append({"path": relative, "line": number, "kind": token_kind, **tag})
        for url in code_smells.hardcoded_urls_in_line(line):
            findings["hardcoded_urls"].append({"path": relative, "line": number, "url": url, **tag})

    # Per file: type name, catch handling, lint disables, test code mixed into production
    mismatched_type = naming_smells.file_type_name_mismatch(relative, language, text)
    if mismatched_type:
        findings["file_type_mismatch"].append({"path": relative, "first_type": mismatched_type, **tag})
    for catch in code_smells.swallowed_catch_findings(text, language):
        findings["swallowed_catch"].append({"path": relative, **catch, **tag})
    for catch in code_smells.unhandled_catch_findings(text, language):
        findings["unhandled_catch"].append({"path": relative, **catch, **tag})
    marker = code_smells.lint_disabled_marker(text)
    if marker:
        findings["lint_disabled_files"].append({"path": relative, "marker": marker, **tag})
    if origin != "test" and _is_test_code_in_production(relative) and not _is_limited_to_non_production(text):
        findings["test_code_in_production"].append({"path": relative})
    return code_lines


def _collect_names(relative, language, line, number, lines, contract, findings, tag):
    """Boolean, abbreviated and meaningless names (overrides skipped, contract files tagged contract)"""
    is_override = naming_smells.is_override_context("\n".join(lines[max(0, number - 3):number - 1]) + line)
    contract_tag = {"contract": contract} if contract else {}
    if not is_override:
        for name in naming_smells.boolean_names_in_line(line, language):
            findings["boolean_names"].append({"path": relative, "line": number, "name": name, **contract_tag, **tag})
        for name in naming_smells.boolean_function_names_in_line(line, language):
            findings["boolean_functions"].append({"path": relative, "line": number, "name": name, **tag})
    for finding_kind, name, word in naming_smells.naming_findings_in_line(line, language):
        target = "abbreviations" if finding_kind == "abbreviation" else "meaningless_names"
        findings[target].append({"path": relative, "line": number, "name": name, "word": word, **tag})


def _is_test_code_in_production(relative: str) -> bool:
    directories = relative.split("/")[:-1]
    return bool(TEST_CODE_DIRECTORY_NAMES & set(directories)) or bool(TEST_CODE_FILE_PATTERN.match(relative.rsplit("/", 1)[-1]))


def _is_limited_to_non_production(text: str) -> bool:
    annotation = PROFILE_ANNOTATION_PATTERN.search(text)
    profiles = set(re.findall(r'"([^"]+)"', annotation.group(1))) if annotation else set()
    return bool(profiles) and profiles <= NON_PRODUCTION_PROFILES


def _without_product_names(test_code_findings: list, inventory: SourceInventory) -> list:
    """Drop Mock* files that stand in for no real file (folder matches stay)"""
    file_names = {relative.rsplit("/", 1)[-1] for relative, *_ in inventory.files}
    kept = []
    for finding in test_code_findings:
        *directories, file_name = finding["path"].split("/")
        mock_name = MOCK_NAME_PATTERN.match(file_name)
        is_product_name = bool(mock_name) and mock_name["real_name"] not in file_names
        if is_product_name and not TEST_CODE_DIRECTORY_NAMES & set(directories):
            continue
        kept.append(finding)
    return kept
