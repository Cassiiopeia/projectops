"""Issue evidence check shared by finish-issue and evidence-gaps: repo setting lookup > detection over body + comments"""
from __future__ import annotations

import urllib.error

from common.evidence import (
    LEVEL_OFF, NO_EVIDENCE_LINE_EXAMPLE, find_evidence, read_evidence_settings,
)
from common.gh_client import GitHubAPIError

# Errors that leave the check undecided instead of failing the command
LOOKUP_ERRORS = (GitHubAPIError, urllib.error.URLError, TimeoutError, ConnectionError)

# Default-branch file holding metadata.template.options.evidence
VERSION_FILE_PATH = "version.yml"

# One line telling the agent how to satisfy the check
EVIDENCE_HINT = (f"attach a result capture (pro-github upload-image), a workflow run link, a log excerpt or a test result table "
                 f"in a comment, or write '{NO_EVIDENCE_LINE_EXAMPLE}' in the report when there is nothing to show")


def load_repo_evidence_settings(api, owner: str, repo: str, pat: str, level_override: str | None = None) -> dict:
    """version.yml on the default branch > evidence settings. An unreadable file falls back to defaults with a warning"""
    try:
        text = api.get_repo_file_text(owner, repo, VERSION_FILE_PATH, pat)
    except LOOKUP_ERRORS as error:
        settings = read_evidence_settings(None, level_override)
        settings["warnings"].append(f"could not read {VERSION_FILE_PATH} for the evidence setting, using defaults: {error}")
        return settings
    return read_evidence_settings(text, level_override)


def check_bodies(bodies: list[str], settings: dict) -> dict:
    """Bodies > {level, kinds_checked, evidence_found, is_missing}. Level off checks nothing"""
    if settings["level"] == LEVEL_OFF:
        return {"level": LEVEL_OFF, "kinds_checked": [], "evidence_found": [], "is_missing": False}
    found = find_evidence(bodies, settings["kinds"])
    return {"level": settings["level"], "kinds_checked": settings["kinds"], "evidence_found": found, "is_missing": not found}
