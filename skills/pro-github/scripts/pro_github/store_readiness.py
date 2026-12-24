"""Store and deploy readiness: installed workflows' needs <-> registered secret names and repo files > per workflow and per wizard.

Pure judgment over local files and name lists (no API calls, never secret values). Wizard facts come from the
project type registry (setup_wizards), so a new wizard is one registry entry.
"""
from __future__ import annotations

import re
from pathlib import Path

from common.project_types import setup_wizards
from common.workflow_scan import list_workflow_files, read_text, read_triggers, read_workflow_name
from pro_github.workflow_requirements import read_workflow_requirements

# Docs site page of a wizard guide (registry `guide` is the slug; English docs at the root)
GUIDE_URL_TEMPLATE = "https://cassiiopeia.github.io/projectops/{slug}"

# Secrets a committed file can replace, and the project files that show the file is needed.
# Same table as PLATFORMS and the reference lists in .github/scripts/firebase_config_files.py (the workflow side)
FILE_BACKED_SECRETS = {
    "GOOGLE_SERVICES_JSON": ("android/app/google-services.json", (
        ("android/app/build.gradle", r"com\.google\.gms\.google-services"),
        ("android/app/build.gradle.kts", r"com\.google\.gms\.google-services"),
        ("android/settings.gradle", r"com\.google\.gms\.google-services"),
        ("android/settings.gradle.kts", r"com\.google\.gms\.google-services"),
    )),
    "GOOGLE_SERVICE_INFO_PLIST": ("ios/Runner/GoogleService-Info.plist", (
        ("ios/Runner.xcodeproj/project.pbxproj", r"GoogleService-Info\.plist"),
    )),
}

_PROJECT_PATH_LINE = re.compile(r"""^\s+[a-z][a-z0-9-]*\s*:\s*["']?([^"'#\n]+?)["']?\s*(?:#.*)?$""")


def find_app_roots(project_root: Path) -> list[Path]:
    """Repo root + version.yml project_paths folders (monorepos keep the app in a subfolder)"""
    roots = [project_root]
    text = read_text(project_root / "version.yml")
    block = re.search(r"^project_paths\s*:\s*\n((?:[ \t]+[^\n]*\n?)*)", text, re.MULTILINE)
    for line in (block.group(1).splitlines() if block else []):
        match = _PROJECT_PATH_LINE.match(line)
        candidate = (project_root / match.group(1).strip()).resolve() if match else None
        if candidate and candidate.is_dir() and candidate not in roots:
            roots.append(candidate)
    return roots


def _exists_in_any(roots: list[Path], relative: str) -> bool:
    return any((root / relative).is_file() for root in roots)


def _is_referenced(roots: list[Path], references) -> bool:
    return any(re.search(pattern, read_text(root / name)) for root in roots for name, pattern in references)


def _wizards_for_secret(name: str) -> list[str]:
    return [wizard["id"] for wizard in setup_wizards() if name in wizard["secrets"]]


def _wizards_for_file(path: str) -> list[str]:
    return [wizard["id"] for wizard in setup_wizards() if path in wizard["files"]]


def _classify_group(group, wizards: list[str], header_required: set[str] | None) -> tuple[bool, str | None]:
    """(is_required, reason): optional signals > produced by a setup wizard > listed as required in the header"""
    if group.is_optional:
        return False, group.optional_reason
    if wizards:
        return True, None
    if header_required is not None and header_required.intersection(group.secrets):
        return True, None
    return False, "not produced by a setup wizard and not listed as required in the workflow header"


def _check_group(group, requirements, available_secrets: set[str], variable_names: set[str], roots: list[Path]) -> dict | None:
    """One secret group > None when satisfied, otherwise a missing entry (required or optional)"""
    if any(name in available_secrets for name in group.secrets) or any(name in variable_names for name in group.variables):
        return None
    wizards = sorted({wizard for name in group.secrets for wizard in _wizards_for_secret(name)})
    is_required, reason = _classify_group(group, wizards, requirements.header_required)
    entry = {"secrets": list(group.secrets), "variables": list(group.variables), "wizards": wizards,
             "is_required": is_required, "reason": reason}
    backing = FILE_BACKED_SECRETS.get(group.secrets[0]) if len(group.secrets) == 1 else None
    if backing:
        path, references = backing
        if _exists_in_any(roots, path):
            return None
        is_needed = _is_referenced(roots, references)
        entry["is_required"] = is_needed
        entry["reason"] = (f"{path} is not committed and the project references it" if is_needed else
                           f"the project does not reference {path}")
    return entry


def _resolve_repo_file(guarded_path: str) -> str | None:
    """Guarded path > app-root-relative repo file, or None for files the job makes itself

    A path with a folder is a repo path. A bare name counts only when it is a wizard file (guards written after
    `cd ios` check `ExportOptions.plist`); other bare names (downloads, generated notes) are skipped.
    """
    if "/" in guarded_path:
        return guarded_path
    wizard_files = [path for wizard in setup_wizards() for path in wizard["files"] if Path(path).name == guarded_path]
    return wizard_files[0] if wizard_files else None


def _trigger_summary(text: str) -> dict:
    triggers = read_triggers(text)
    push = triggers.get("push")
    return {
        "events": sorted(triggers),
        "push_branches": None if push is None else (push.get("branches") or ["(any)"]),
        "can_dispatch": "workflow_dispatch" in triggers,
    }


def check_workflow(path: Path, available_secrets: set[str], variable_names: set[str], roots: list[Path]) -> dict:
    text = read_text(path)
    requirements = read_workflow_requirements(text)
    missing = [entry for entry in (_check_group(group, requirements, available_secrets, variable_names, roots)
                                   for group in requirements.groups) if entry]
    repo_files = [path for path in (_resolve_repo_file(relative) for relative in requirements.required_files) if path]
    missing_files = [{"path": relative, "wizards": _wizards_for_file(relative)}
                     for relative in repo_files if not _exists_in_any(roots, relative)]
    missing_required = [entry for entry in missing if entry["is_required"]]
    status = ("no_secrets" if not requirements.groups and not requirements.required_files else
              "missing" if missing_required or missing_files else "ready")
    return {
        "file": path.name,
        "name": read_workflow_name(text),
        "status": status,
        "trigger": _trigger_summary(text),
        "missing_required": missing_required,
        "missing_optional": [entry for entry in missing if not entry["is_required"]],
        "missing_files": missing_files,
        "environments": requirements.environments,
    }


def find_android_release_debug_signing(roots: list[Path]) -> list[dict]:
    """Release build type signed with the debug key (Play Console rejects it)"""
    findings = []
    for root in roots:
        for name in ("android/app/build.gradle", "android/app/build.gradle.kts"):
            text = read_text(root / name)
            release = re.search(r"\brelease\s*\{(.*?)\n\s*\}", text, re.DOTALL)
            if release and re.search(r"signingConfig\s*=?\s*signingConfigs\.(debug\b|getByName\(\s*\"debug\"\s*\))", release.group(1)):
                findings.append({"check": "android_release_signed_with_debug_key", "file": name,
                                 "wizards": ["flutter-playstore"],
                                 "detail": "the release build type signs with the debug key; Play Console rejects that upload"})
    return findings


# Firebase settings in workflow env that are still a template placeholder or sample value (the upload then fails with 400)
FIREBASE_SETTING_LINE = re.compile(r"""^\s+(FIREBASE_APP_ID|FIREBASE_TESTER_GROUP)\s*:\s*["']?([^"'#\n]*?)["']?\s*(?:#.*)?$""",
                                   re.MULTILINE)
FIREBASE_UNSET_VALUES = {"", "your-firebase-app-id"}
# Registered only by repos that distribute through Firebase; without it the workflows skip the upload
FIREBASE_SERVICE_ACCOUNT_SECRET = "FIREBASE_SERVICE_ACCOUNT_JSON_BASE64"
# Secrets holding the app's .env, and the repository file the store build merges over it
ENV_FILE_SECRETS = ("ENV_FILE", "ENV")
PUBLIC_SETTINGS_FILE = ".github/config/public.env"


def find_unset_firebase_settings(project_root: Path, available_secrets: set[str]) -> list[dict]:
    """Firebase workflows whose FIREBASE_APP_ID / FIREBASE_TESTER_GROUP env is still a {PLACEHOLDER} or sample value
    (checked only when the Firebase service account secret is registered)"""
    findings = []
    if FIREBASE_SERVICE_ACCOUNT_SECRET not in available_secrets:
        return findings
    for path in list_workflow_files(project_root):
        unset_keys = [key for key, value in FIREBASE_SETTING_LINE.findall(read_text(path))
                      if key == "FIREBASE_APP_ID" and (value in FIREBASE_UNSET_VALUES or value.startswith("{"))
                      or key == "FIREBASE_TESTER_GROUP" and value.startswith("{")]
        if unset_keys:
            findings.append({"check": "firebase_setting_placeholder", "file": f".github/workflows/{path.name}",
                             "wizards": ["flutter-firebase"],
                             "detail": f"{', '.join(unset_keys)} still a template value; the Firebase upload fails until it is set"})
    return findings


def find_settings_kept_in_secret(project_root: Path, available_secrets: set[str]) -> list[dict]:
    """Store workflows merge .github/config/public.env; with only an env secret, non-secret values cannot be reviewed
    Advice only: it never changes the verdict
    """
    if not available_secrets & set(ENV_FILE_SECRETS) or (project_root / PUBLIC_SETTINGS_FILE).is_file():
        return []
    if not any("store_build_guard.py" in read_text(path) for path in list_workflow_files(project_root)):
        return []
    return [{"check": "app_settings_only_in_secret",
             "detail": f"server addresses and switches inside the env secret cannot be read back: run "
                       f"`python3 .github/scripts/store_build_guard.py split .env`, commit {PUBLIC_SETTINGS_FILE}, "
                       f"register the .secret-only file as ENV_FILE"}]


# Project checks: function(roots) > findings. Each finding names the wizard that fixes it
PROJECT_CHECKS = (find_android_release_debug_signing,)


def summarize_wizards(workflows: list[dict], findings: list[dict]) -> list[dict]:
    """Per wizard: the workflows waiting on it and what it would produce (missing secrets and files)"""
    by_id: dict[str, dict] = {}
    for wizard in setup_wizards():
        by_id[wizard["id"]] = {
            "id": wizard["id"], "label": wizard["label"], "project_type": wizard["project_type"],
            "web_page": wizard["web_page"], "guide": GUIDE_URL_TEMPLATE.format(slug=wizard["guide"]),
            "workflows": [], "missing_secrets": [], "missing_files": [], "project_findings": [],
        }

    def add(wizard_id: str, key: str, value: str) -> None:
        bucket = by_id.get(wizard_id)
        if bucket is not None and value not in bucket[key]:
            bucket[key].append(value)

    for workflow in workflows:
        for entry in workflow["missing_required"]:
            for wizard_id in entry["wizards"]:
                add(wizard_id, "workflows", workflow["file"])
                for name in entry["secrets"]:
                    add(wizard_id, "missing_secrets", name)
        for entry in workflow["missing_files"]:
            for wizard_id in entry["wizards"]:
                add(wizard_id, "workflows", workflow["file"])
                add(wizard_id, "missing_files", entry["path"])
    for finding in findings:
        for wizard_id in finding["wizards"]:
            add(wizard_id, "project_findings", finding["check"])
    return [bucket for bucket in by_id.values() if bucket["workflows"] or bucket["project_findings"]]


def build_readiness_report(project_root: Path, available_secrets: set[str], variable_names: set[str]) -> dict:
    """Local workflows + names > {workflows, wizards, unmapped, project_findings, verdict}"""
    roots = find_app_roots(project_root)
    workflows = [check_workflow(path, available_secrets, variable_names, roots) for path in list_workflow_files(project_root)]
    workflows = [workflow for workflow in workflows if workflow["status"] != "no_secrets"]
    findings = [finding for check in PROJECT_CHECKS for finding in check(roots)] + find_unset_firebase_settings(project_root, available_secrets)
    unmapped = sorted({name for workflow in workflows for entry in workflow["missing_required"]
                       if not entry["wizards"] for name in entry["secrets"]})
    is_missing = any(workflow["status"] == "missing" for workflow in workflows) or bool(findings)
    return {
        "verdict": "no_workflows" if not workflows else ("missing" if is_missing else "ready"),
        "app_roots": [str(root) for root in roots],
        "workflows": workflows,
        "wizards": summarize_wizards(workflows, findings),
        "unmapped_missing_secrets": unmapped,
        "project_findings": findings,
        "advice": find_settings_kept_in_secret(project_root, available_secrets),
    }
