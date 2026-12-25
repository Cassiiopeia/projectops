"""merge-pr gate: a repository that asks for the code-consult record gets no work PR merged without it
Setting: version.yml metadata.template.options.merge_gate { code_consult: true } (missing = off)
Release and sync PRs (head is the default or development branch) and PRs that change documents only are not asked
"""
from __future__ import annotations

import re

from common.version_options import read_block, read_template_option
from pro_github.issue_evidence import LOOKUP_ERRORS, VERSION_FILE_PATH

CODE_CONSULT_LINE = re.compile(r"code-consult:\s*found\s+\d+", re.IGNORECASE)
CODE_CONSULT_LINE_EXAMPLE = "code-consult: found 2, fixed 2, left 0"
DOCUMENT_PATH = re.compile(r"\.(md|mdx|rst|txt|png|jpe?g|gif|webp|svg)$|(^|/)docs/", re.IGNORECASE)


def check(api, owner: str, repo: str, number: int, pat: str) -> dict:
    """{is_missing, warnings}: is_missing only when the gate is on, the PR is work code and its text lacks the line"""
    try:
        text = api.get_repo_file_text(owner, repo, VERSION_FILE_PATH, pat)
    except LOOKUP_ERRORS as error:
        return {"is_missing": False, "warnings": [f"could not read {VERSION_FILE_PATH} for the merge gate, not checked: {error}"]}
    settings = read_template_option(text or "", "merge_gate") or {}
    if settings.get("code_consult") is not True:
        return {"is_missing": False, "warnings": []}
    pull = api.get_pull_detail(owner, repo, number, pat)
    if CODE_CONSULT_LINE.search(pull["body"]) or _is_branch_sync(text, owner, repo, pull):
        return {"is_missing": False, "warnings": []}
    files = api.list_pull_file_names(owner, repo, number, pat)
    return {"is_missing": not files or not all(DOCUMENT_PATH.search(name) for name in files), "warnings": []}


def _is_branch_sync(version_yml_text: str, owner: str, repo: str, pull: dict) -> bool:
    """A release or sync PR: the repository's own default or development branch is the head; its changes were gated before"""
    metadata = read_block(version_yml_text, ("metadata",)) or {}
    long_lived = {metadata.get("default_branch") or "main",
                  metadata.get("development_branch") or metadata.get("deploy_branch") or "develop"}
    is_own_branch = (pull.get("head_repo") or "").lower() == f"{owner}/{repo}".lower()
    return is_own_branch and pull["head"] in long_lived
