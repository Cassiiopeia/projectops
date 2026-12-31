#!/usr/bin/env python3
"""Shared stable entry point for projectops skill CLIs: finds the newest installed script and passes arguments through (#942).

    python3 ~/.projectops/bin/projectops_cli.py <skill> <subcommand> [args...]
    e.g. projectops_cli.py github get-issue o r 12  /  commit commit --message-file m.txt

This file itself is copied to `~/.projectops/bin/projectops_cli.py` — it uses only the standard library and imports
no other module. The copy does not know where it came from, so it searches. Every skill uses the same lookup
rules as pro-launch's stable entry point (`launch_cli.py`).

Lookup order: PROJECTOPS_SKILLS_ROOT (explicit) > the current folder if it is a checkout > highest version in the plugin cache
> unversioned install. OMP's flat plugin cache is included alongside the Claude and Codex cache layouts. Extras skills
(EXTRAS_SKILL_CLIS) follow the same order inside the projectops-extras plugin.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

# Stable entry point content revision: overwrite only when higher than the installed one (+1 when this file, SKILL_CLIS or EXTRAS_SKILL_CLIS changes, otherwise new skills get bad_args)
RESOLVER_REVISION = 18
STABLE_ENTRYPOINT_NAME = "projectops_cli.py"
STABLE_ENTRYPOINT_MODE = 0o755
SKILLS_ROOT_ENV = "PROJECTOPS_SKILLS_ROOT"
LAUNCH_SCRIPTS_ENV = "PROJECTOPS_LAUNCH_SCRIPTS"
CLAUDE_CONFIG_DIR_ENV = "CLAUDE_CONFIG_DIR"
# On Windows, python3 may be the Microsoft Store stub
STABLE_ENTRYPOINT_COMMAND = f"{'python' if sys.platform == 'win32' else 'python3'} ~/.projectops/bin/projectops_cli.py <skill>"

# Skill name > (skill folder, CLI file)
SKILL_CLIS = {
    "github": ("pro-github", "github_cli.py"),
    "commit": ("pro-commit", "commit_cli.py"),
    "report": ("pro-report", "report_cli.py"),
    "review": ("pro-review", "review_cli.py"),
    "testcase": ("pro-testcase", "testcase_cli.py"),
    "changelog-deploy": ("pro-changelog-deploy", "changelog_cli.py"),
    "init-worktree": ("pro-init-worktree", "worktree_cli.py"),
    "figma": ("pro-figma", "figma_cli.py"),
    "agent-test": ("pro-agent-test", "e2e_cli.py"),
    "ui-design": ("pro-ui-design", "ui_design_cli.py"),
    "presentation": ("pro-presentation", "presentation_cli.py"),
    "oss-consult": ("pro-oss-consult", "oss_cli.py"),
    "launch": ("pro-launch", "launch_cli.py"),
    "image": ("pro-image", "image_cli.py"),
    "code-consult": ("pro-code-consult", "arch_cli.py"),
    "skill-creator": ("pro-skill-creator", "skill_cli.py"),
    # Settings are shared by every skill: the CLI lives in the root scripts folder, found from the pro-github one
    "prefs": ("pro-github", "../../../scripts/prefs_cli.py"),
}
# Optional projectops-extras plugin: same shape; checkout plugins/projectops-extras/skills, cache */projectops-extras/<version>
EXTRAS_SKILL_CLIS = {
    "usage-guard": ("pro-usage-guard", "usage_cli.py"),
    "disk-cleanup": ("pro-disk-cleanup", "disk_cli.py"),
    "remote-link": ("pro-remote-link", "remote_link_cli.py"),
    "brain": ("pro-brain", "brain_cli.py"),
    "gbrain": ("pro-gbrain", "gbrain_cli.py"),
    "skill-bug": ("pro-skill-bug", "bug_cli.py"),
    "orchestra": ("pro-orchestra", "orchestra_cli.py"),
}
CORE_PLUGIN_NAME = "projectops"
EXTRAS_PLUGIN_NAME = "projectops-extras"
EXTRAS_CHECKOUT_PARTS = ("plugins", EXTRAS_PLUGIN_NAME)
EXTRAS_INSTALL_COMMAND = "claude plugin install projectops-extras@projectops-marketplace --scope user"

_VERSIONED_CACHE_GLOBS = (".claude*/plugins/cache", ".codex/plugins/cache")
_OMP_CACHE_ROOT_PARTS = (".omp", "plugins", "cache", "plugins")
_OMP_PLUGIN_CACHE_PREFIX = "projectops-marketplace___"
_UNVERSIONED_BASES = (".cursor/skills", ".copilot/skills", ".gemini/extensions", ".pi/agent/git",
                      ".gemini/config/plugins", ".qwen/extensions", ".copilot/installed-plugins")
_UNVERSIONED_WALK_MAX_DEPTH = 6
# Whole folder name: a half-written update folder (4.167.3.tmp~741b6e92) is not a version
_SEMVER_PATTERN = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+][0-9A-Za-z.-]+)?$")
_REVISION_PATTERN = re.compile(r"^RESOLVER_REVISION = (\d+)", re.MULTILINE)


def normalize_skill_name(name: str) -> str:
    """'pro-github' > 'github'"""
    return name[4:] if name.startswith("pro-") else name


def is_known_skill(skill: str) -> bool:
    return skill in SKILL_CLIS or skill in EXTRAS_SKILL_CLIS


def is_extras_skill(skill: str) -> bool:
    return skill in EXTRAS_SKILL_CLIS


def skill_cli(skill: str) -> tuple:
    """Skill name > (skill folder, CLI file), core or extras"""
    return EXTRAS_SKILL_CLIS[skill] if is_extras_skill(skill) else SKILL_CLIS[skill]


def plugin_name(skill: str) -> str:
    return EXTRAS_PLUGIN_NAME if is_extras_skill(skill) else CORE_PLUGIN_NAME


def checkout_skills_folder(root: Path, skill: str) -> Path:
    """Folder holding the skill folders in a checkout: <root>/skills (core) or <root>/plugins/projectops-extras/skills"""
    return root.joinpath(*EXTRAS_CHECKOUT_PARTS, "skills") if is_extras_skill(skill) else root / "skills"


def is_scripts_dir(path: Path, skill: str) -> bool:
    folder, cli_file = skill_cli(skill)
    return path.name == "scripts" and path.parent.name == folder and (path / cli_file).is_file()


def parse_version(text: str):
    match = _SEMVER_PATTERN.match(text)
    return tuple(int(part) for part in match.groups()) if match else None


def versioned_cache_roots(home: Path, environment: dict) -> list:
    """Plugin cache roots (CLAUDE_CONFIG_DIR > ~/.claude* > ~/.codex > ~/.omp), each real path once"""
    candidates = []
    config_dir = environment.get(CLAUDE_CONFIG_DIR_ENV)
    if config_dir:
        candidates.append(Path(config_dir).expanduser() / "plugins" / "cache")
    for pattern in _VERSIONED_CACHE_GLOBS:
        candidates.extend(sorted(home.glob(pattern)))
    candidates.append(home.joinpath(*_OMP_CACHE_ROOT_PARTS))
    roots, seen = [], set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if candidate.is_dir() and resolved not in seen:
            seen.add(resolved)
            roots.append(candidate)
    return roots


def find_versioned_scripts(skill: str, home: Path, environment: dict) -> list:
    """Every (version, script folder) in the plugin cache"""
    folder = skill_cli(skill)[0]
    omp_prefix = f"{_OMP_PLUGIN_CACHE_PREFIX}{plugin_name(skill)}___"
    found = []
    for cache_root in versioned_cache_roots(home, environment):
        for candidate in cache_root.glob(f"*/{plugin_name(skill)}/*/skills/{folder}/scripts"):
            version = parse_version(candidate.parents[2].name)
            if version and is_scripts_dir(candidate, skill):
                found.append((version, candidate))
        for candidate in cache_root.glob(f"{omp_prefix}*/skills/{folder}/scripts"):
            bundle_name = candidate.parents[2].name
            version = parse_version(bundle_name[len(omp_prefix):]) if bundle_name.startswith(omp_prefix) else None
            if version and is_scripts_dir(candidate, skill):
                found.append((version, candidate))
    return found


def _cached_script_version(scripts_dir: Path, skill: str):
    """Version of a script in a Claude/Codex cache or OMP's flat plugin bundle."""
    parts = scripts_dir.resolve().parts
    if len(parts) >= 5 and parts[-5] == plugin_name(skill):
        return parse_version(parts[-4])
    prefix = f"{_OMP_PLUGIN_CACHE_PREFIX}{plugin_name(skill)}___"
    if len(parts) >= 4 and parts[-3:-1] == ("skills", skill_cli(skill)[0]) and parts[-4].startswith(prefix):
        return parse_version(parts[-4][len(prefix):])
    return None


def find_checkout_scripts(skill: str, start: Path):
    folder = skill_cli(skill)[0]
    for parent in (start, *start.parents):
        candidate = checkout_skills_folder(parent, skill) / folder / "scripts"
        if is_scripts_dir(candidate, skill):
            return candidate
    return None


def _walk_unversioned(base: Path, skill: str):
    if not base.is_dir():
        return None
    for root, directories, _files in os.walk(base):
        root_path = Path(root)
        if root_path.name == "scripts" and is_scripts_dir(root_path, skill):
            return root_path
        depth = len(root_path.relative_to(base).parts)
        directories[:] = [] if depth >= _UNVERSIONED_WALK_MAX_DEPTH else [
            name for name in directories if name not in ("node_modules", ".git", "__pycache__")]
    return None


def readable_cwd(environment=None):
    """Current folder path. If getcwd fails (macOS protected folder EPERM, deleted folder), re-enter $PWD and retry; None if it still fails (#1131)"""
    try:
        return Path.cwd()
    except OSError:
        pass
    shell_folder = (os.environ if environment is None else environment).get("PWD", "")
    if not os.path.isabs(shell_folder):
        return None
    try:
        os.chdir(shell_folder)
        return Path.cwd()
    except OSError:
        return None


def resolve_scripts_dir(skill: str, cwd=None, home=None, environment=None):
    """First script folder in lookup order (see module docstring). None if not found"""
    environment = os.environ if environment is None else environment
    cwd = readable_cwd(environment) if cwd is None else cwd
    home = Path.home() if home is None else home
    # pro-launch's own entry point honors this variable, so this one must too
    launch_override = environment.get(LAUNCH_SCRIPTS_ENV) if skill == "launch" else None
    if launch_override and is_scripts_dir(Path(launch_override).expanduser(), skill):
        return Path(launch_override).expanduser()
    override = environment.get(SKILLS_ROOT_ENV)
    if override:
        return find_override_scripts(skill, Path(override).expanduser())
    # If the current folder is unreadable, skip only the checkout lookup
    checkout = find_checkout_scripts(skill, cwd.resolve()) if cwd else None
    if checkout:
        return checkout
    versioned = find_versioned_scripts(skill, home, environment)
    if versioned:
        return max(versioned, key=lambda version_and_path: version_and_path[0])[1]
    for base in _UNVERSIONED_BASES:
        found = _walk_unversioned(home / base, skill)
        if found:
            return found
    return None


def find_override_scripts(skill: str, root: Path):
    """PROJECTOPS_SKILLS_ROOT: a checkout or a plugin root (an extras plugin root holds skills/ directly)"""
    folder = skill_cli(skill)[0]
    candidates = [checkout_skills_folder(root, skill) / folder / "scripts"]
    if is_extras_skill(skill):
        candidates.append(root / "skills" / folder / "scripts")
    return next((candidate for candidate in candidates if is_scripts_dir(candidate, skill)), None)


def newer_installed_info(running_scripts_dir: Path, skill: str, home=None, environment=None):
    """{running, installed, use} when running from an old cached version, else None (checkouts are not compared)"""
    running_version = _cached_script_version(running_scripts_dir, skill)
    environment = os.environ if environment is None else environment
    versions = find_versioned_scripts(skill, Path.home() if home is None else home, environment)
    newest = max(versions)[0] if versions else None
    if not running_version or not newest or newest <= running_version:
        return None
    return {"running": ".".join(map(str, running_version)), "installed": ".".join(map(str, newest)),
            "use": f"{STABLE_ENTRYPOINT_COMMAND}"}


def _installed_revision(entrypoint: Path) -> int:
    try:
        match = _REVISION_PATTERN.search(entrypoint.read_text(encoding="utf-8"))
    except OSError:
        return -1
    return int(match.group(1)) if match else -1


def refresh_stable_entrypoint(projectops_home: Path) -> bool:
    """Sync {projectops_home}/bin/projectops_cli.py to this file. True if changed (no write when installed revision is equal or higher)"""
    entrypoint = projectops_home / "bin" / STABLE_ENTRYPOINT_NAME
    if _installed_revision(entrypoint) >= RESOLVER_REVISION:
        return False
    entrypoint.parent.mkdir(parents=True, exist_ok=True)
    temporary = entrypoint.with_name(f"{entrypoint.name}.{os.getpid()}.tmp")
    temporary.write_text(Path(__file__).read_text(encoding="utf-8"), encoding="utf-8")
    os.chmod(temporary, STABLE_ENTRYPOINT_MODE)
    os.replace(temporary, entrypoint)
    return True


def scripts_not_found_message(skill: str) -> str:
    folder = skill_cli(skill)[0]
    if is_extras_skill(skill):
        return json.dumps({"ok": False, "code": "scripts_not_found", "plugin": EXTRAS_PLUGIN_NAME,
                           "summary": f"{folder} is in the optional {EXTRAS_PLUGIN_NAME} plugin and no installed copy was found",
                           "next": f"install it ({EXTRAS_INSTALL_COMMAND}) or set {SKILLS_ROOT_ENV} to a projectops checkout"})
    return json.dumps({"ok": False, "code": "scripts_not_found", "plugin": CORE_PLUGIN_NAME,
                       "summary": f"no installed {folder} scripts found",
                       "next": f"install the projectops plugin or set {SKILLS_ROOT_ENV}"})


def find_newer_resolver(cwd=None, home=None, environment=None):
    """Installed copy of this file with a higher RESOLVER_REVISION (checkout > plugin cache), else None"""
    environment = os.environ if environment is None else environment
    home = Path.home() if home is None else home
    cwd = readable_cwd(environment) if cwd is None else cwd
    candidates = []
    override = environment.get(SKILLS_ROOT_ENV)
    if override:
        candidates.append(Path(override).expanduser() / "scripts" / STABLE_ENTRYPOINT_NAME)
    if cwd:
        candidates.extend(parent / "scripts" / STABLE_ENTRYPOINT_NAME for parent in (cwd.resolve(), *cwd.resolve().parents))
    for cache_root in versioned_cache_roots(home, environment):
        candidates.extend(path for path in cache_root.glob(f"*/{CORE_PLUGIN_NAME}/*/scripts/{STABLE_ENTRYPOINT_NAME}")
                          if parse_version(path.parents[1].name))
        omp_prefix = f"{_OMP_PLUGIN_CACHE_PREFIX}{CORE_PLUGIN_NAME}___"
        candidates.extend(cache_root.glob(f"{omp_prefix}*/scripts/{STABLE_ENTRYPOINT_NAME}"))
    newest, newest_revision = None, RESOLVER_REVISION
    for candidate in candidates:
        revision = _installed_revision(candidate) if candidate.is_file() else -1
        if revision > newest_revision:
            newest, newest_revision = candidate, revision
    return newest


def _replace_stable_entrypoint(source: Path) -> None:
    """Copy a newer resolver over the installed entry point (failure only skips the update)"""
    entrypoint = Path(__file__).resolve()
    if entrypoint.name != STABLE_ENTRYPOINT_NAME or entrypoint.parent.name != "bin":
        return
    temporary = entrypoint.with_name(f"{entrypoint.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        os.chmod(temporary, STABLE_ENTRYPOINT_MODE)
        os.replace(temporary, entrypoint)
    except OSError:
        temporary.unlink(missing_ok=True)


def main(arguments: list) -> int:
    if arguments and not is_known_skill(normalize_skill_name(arguments[0])):
        # Unknown skill: an older entry point than the installed plugins > update itself and run the newer one
        newer = find_newer_resolver()
        if newer is not None:
            _replace_stable_entrypoint(newer)
            return subprocess.call([sys.executable, str(newer), *arguments])
    if not arguments or not is_known_skill(normalize_skill_name(arguments[0])):
        print(json.dumps({"ok": False, "code": "bad_args", "summary": "usage: projectops_cli.py <skill> <subcommand> ...",
                          "available_skills": sorted([*SKILL_CLIS, *EXTRAS_SKILL_CLIS]),
                          "next": "pass a skill name as the first argument"}))
        return 1
    skill = normalize_skill_name(arguments[0])
    # Child CLIs also resolve relative paths against the current folder, so stop with JSON instead of a traceback
    if readable_cwd() is None:
        print('{"ok": false, "code": "cwd_unreadable", "summary": "cannot read the current folder (macOS privacy '
              'protection or a deleted folder)", "next": "cd into the project folder again (or cd ~ and pass '
              'absolute paths such as --root/--deck), then retry"}')
        return 1
    scripts_dir = resolve_scripts_dir(skill)
    if scripts_dir is None:
        print(scripts_not_found_message(skill))
        return 1
    command = [sys.executable, str(scripts_dir / skill_cli(skill)[1]), *arguments[1:]]
    if sys.platform != "win32":
        # Replace this process: one Python per call instead of two (Windows would return before the child ends)
        sys.stdout.flush()
        os.execv(sys.executable, command)
    return subprocess.call(command)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
