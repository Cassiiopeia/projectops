#!/usr/bin/env python3
"""Store release switchboard: show, check and set the switches of .github/config/store-deploy.json — stdlib only.

Called through store_deploy_config.py (show | check | set), so a person or an agent reads and changes the store
release behavior in one place and learns what an automatic release will do before it happens.

  show   what an automatic release does per platform, and which layer each value came from
         (manual run input > config file > repo variable > default). Repo variables are not readable from a checkout:
         pass the ones you know with --variable NAME=VALUE
  check  simulate the real automatic path (a workflow woken with no inputs, GitHub fills each input's default)
         and fail when a workflow default or a config error would change what the file says
  set    change one switch, print the change, write only with --apply; an invalid value or combination is refused.
         Plain words work for Android: `set android track internal|closed|open`, `production_rollout 10%`,
         `release_after_approval by hand`. With --personal it changes the personal default instead of the repo file
  adopt  record the personal default in a repo that has no store setting yet (dry by default, --apply writes)

Personal default: `github.changelog_deploy.store_defaults` in the projectops user config, same shape as store-deploy.json.
Precedence: a repo's own store-deploy.json always wins. When the repo has no store setting at all, `show` lists the
personal default as pending and only `adopt` records it; `set` writes just what it is asked to and names the personal
keys it leaves out. A deploy never reads the user config: only what is recorded in the repo file reaches `resolve`.

Output: plain words by default, one JSON object with --json.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import store_deploy_config as config

COMMANDS = ("show", "check", "set", "adopt")
CONFIG_FILE_NAME = Path(config.DEFAULT_PATH).name
WORKFLOW_DIR = ".github/workflows"
# Repo variable that sets the deploy mode when the file does not
DEPLOY_MODE_VARIABLES = {"android": "ANDROID_DEPLOY_MODE", "ios": "IOS_DEPLOY_MODE"}
STORE_RELEASE_MODE_VARIABLE = "STORE_RELEASE_MODE"
DEFAULT_DEPLOY_MODE = "store_only"
# Workflow inputs that carry a store setting: left at default they must mean "no choice" so the file and the variables decide
CHOICE_INPUTS = ("deploy_mode", "promote_to_closed_testing", "promote_to_open_testing", "store_release_mode", "store_review")
# Input > the store-deploy.json key it would override (None: only a repo variable or the default sits under it)
INPUT_CONFIG_KEYS = {"deploy_mode": "deploy_mode", "promote_to_closed_testing": "promote_closed_testing",
                     "promote_to_open_testing": "promote_open_testing", "store_release_mode": "release_after_approval"}
# store-deploy.json key > (workflow input, env name the resolve step needs so that input still wins in a manual run)
RESOLVE_INPUT_ENVS = {"deploy_mode": ("deploy_mode", "INPUT_DEPLOY_MODE"),
                      "promote_closed_testing": ("promote_to_closed_testing", "INPUT_PROMOTE_TO_CLOSED_TESTING"),
                      "promote_open_testing": ("promote_to_open_testing", "INPUT_PROMOTE_TO_OPEN_TESTING"),
                      "release_after_approval": ("store_release_mode", "INPUT_STORE_RELEASE_MODE")}
# Keys `set` may change in a platform section, by value shape
BOOLEAN_KEYS = ("auto_submit_on_push", "promote_closed_testing", "promote_open_testing", config.WAIT_FOR_REVIEW_KEY)
NUMBER_KEYS = ("review_cooldown_hours",)
TEXT_KEYS = ("deploy_mode", "production_rollout", "release_after_approval")
# Android in plain words: `set android track <word>` sets the testing tracks a release reaches and keeps production off
TRACK_KEY = "track"
# Track word > (promote_closed_testing, promote_open_testing); every word sets deploy_mode to store_only
TRACK_WORDS = {"internal": (False, False), "closed": (True, False), "open": (True, True)}
# Words for production_rollout = 1.0
FULL_ROLLOUT_WORDS = ("full", "all", "everyone")
# release_after_approval words > stored value
RELEASE_WORDS = {"auto": "auto", "automatic": "auto", "automatically": "auto",
                 "manual": "manual", "by hand": "manual", "by-hand": "manual", "by_hand": "manual", "hand": "manual"}
# The store "What's New" switches sit outside the platform sections: set store whats_new.fixed true
WHATS_NEW_PLATFORM_WORD = "store"
WHATS_NEW_KEYS = ("whats_new.fixed", "whats_new.text")
# Platform > deploy mode > what an automatic release does at the store (plain words)
MODE_EFFECT = {
    "ios": {
        "store_only": "uploads the build to TestFlight only",
        "store_prepare": "uploads to TestFlight, then prepares the App Store version (a person presses submit)",
        "store_submit": "uploads to TestFlight and submits the version for App Store review",
    },
    "android": {
        "store_only": "uploads the build to internal testing only",
        "store_prepare": "uploads to internal testing and puts a production draft in Play Console (a person starts the rollout)",
        "store_submit": "uploads to internal testing and submits production for Play review",
    },
}
# Old deploy mode names the Fastfile still accepts
MODE_ALIASES = {"testflight_only": "store_only", "appstore_prepare": "store_prepare", "appstore_submit": "store_submit"}
DEFAULT_RELEASE_AFTER_APPROVAL = "auto"
DEFAULT_PRODUCTION_ROLLOUT = "1.0"
# Repo variables under the Android keys of the file (file > variable > default)
ANDROID_KEY_VARIABLES = {"production_rollout": "ANDROID_PRODUCTION_ROLLOUT",
                         "promote_closed_testing": "ANDROID_PROMOTE_TO_CLOSED_TESTING",
                         "promote_open_testing": "ANDROID_PROMOTE_TO_OPEN_TESTING",
                         "release_after_approval": STORE_RELEASE_MODE_VARIABLE}
# Sections of store-deploy.json that hold a store setting; a file with none of them counts as no store setting
STORE_SECTIONS = ("android", "ios", "whats_new")
# Personal default: user config > github > changelog_deploy > store_defaults. Same home lookup as
# scripts/common/projectops_paths.py (PROJECTOPS_HOME, else ~/.projectops); this file is copied into app repos without that module
PERSONAL_HOME_ENV = "PROJECTOPS_HOME"
PERSONAL_HOME_FOLDER = ".projectops"
PERSONAL_KEYS = ("github", "changelog_deploy", "store_defaults")
PERSONAL_LAYER = "personal default"


# Show

def describe(data: dict | None, variables: dict, source: str = CONFIG_FILE_NAME) -> dict:
    """{platform: {deploy_mode: {value, layer}, automatic_release: words, ...}} for both platforms.

    source names the layer the data came from: store-deploy.json, or the personal default.
    """
    return {platform: _describe_platform(data or {}, platform, variables, source) for platform in config.PLATFORMS}


def _describe_platform(data: dict, platform: str, variables: dict, source: str = CONFIG_FILE_NAME) -> dict:
    section = data.get(platform) if isinstance(data.get(platform), dict) else {}
    mode, layer = _deploy_mode_with_layer(section, platform, variables, source)
    is_auto_submit = section.get("auto_submit_on_push") is True
    is_review_mode = mode in config.REVIEW_MODES
    automatic_mode = mode if (not is_review_mode or is_auto_submit) else DEFAULT_DEPLOY_MODE
    notes = []
    if is_review_mode and not is_auto_submit:
        notes.append(f"deploy_mode is {mode}, but an automatic release stops at store_only: set auto_submit_on_push to true "
                     "to let it go on, or pick deploy_mode in a manual run")
    if is_auto_submit and not is_review_mode:
        notes.append("auto_submit_on_push is true but deploy_mode is store_only, so nothing is submitted")
    report = {"deploy_mode": {"value": mode, "layer": layer},
              "auto_submit_on_push": _layered(section, "auto_submit_on_push", False, source),
              "automatic_release": "",
              "manual_run": "A manual run uses the deploy_mode picked in Actions; left at default it follows the lines above.",
              "notes": notes}
    if platform == "android":
        android = {key: _layered(section, key, default, source, variables, ANDROID_KEY_VARIABLES[key])
                   for key, default in (("production_rollout", DEFAULT_PRODUCTION_ROLLOUT),
                                        ("promote_closed_testing", True), ("promote_open_testing", False))}
        report["production_rollout"] = android["production_rollout"]
        report["promote_closed_testing"] = android["promote_closed_testing"]
        report["promote_open_testing"] = android["promote_open_testing"]
        report["review_cooldown_hours"] = _layered(section, "review_cooldown_hours", config.DEFAULT_REVIEW_COOLDOWN_HOURS, source)
        report["release_after_approval"] = _layered(section, "release_after_approval", DEFAULT_RELEASE_AFTER_APPROVAL, source,
                                                    variables, STORE_RELEASE_MODE_VARIABLE)
        report[config.WAIT_FOR_REVIEW_KEY] = _layered(section, config.WAIT_FOR_REVIEW_KEY, False, source)
        effect = _android_effect(automatic_mode, report)
        notes += _android_notes(mode, automatic_mode, report)
        if report[config.WAIT_FOR_REVIEW_KEY]["value"] is True:
            notes.append("wait_for_review is on: while the app has no published production release, or one is in review, "
                         "automatic and manual runs upload nothing (force_upload_during_review overrides one run)")
    else:
        variable = variables.get(STORE_RELEASE_MODE_VARIABLE)
        report["release_after_approval"] = {"value": variable or DEFAULT_RELEASE_AFTER_APPROVAL,
                                            "layer": f"repo variable {STORE_RELEASE_MODE_VARIABLE}" if variable else "default"}
        effect = MODE_EFFECT[platform].get(automatic_mode, f"runs with the unknown mode {mode}")
    report["automatic_release"] = f"An automatic release {effect}."
    report["whats_new"] = _whats_new(data, source)
    return report


def _is_on(entry: dict) -> bool:
    """A layered true/false switch; a repo variable arrives as text."""
    value = entry["value"]
    return value is True or str(value).strip().lower() == "true"


def _android_effect(mode: str, report: dict) -> str:
    """What an automatic release does at Play, in plain words: the testing tracks, then the production step."""
    tracks = ["internal testing"]
    tracks += ["closed testing"] if _is_on(report["promote_closed_testing"]) else []
    tracks += ["open testing"] if _is_on(report["promote_open_testing"]) else []
    listed = ", ".join(tracks[:-1]) + f" and {tracks[-1]}" if len(tracks) > 1 else "internal testing only"
    upload = f"uploads the build to {listed}"
    is_manual_release = str(report["release_after_approval"]["value"]).strip() == "manual"
    if mode == "store_only":
        return upload
    if mode == "store_prepare" or (mode == "store_submit" and is_manual_release):
        return (f"{upload}, then puts production in Play Console as a draft: a person starts the rollout there, "
                "which also sends it for review")
    if mode == "store_submit":
        return f"{upload}, then submits production for Play review; when approved it goes live to {_rollout_words(report)}"
    return f"runs with the unknown mode {mode}"


def _rollout_words(report: dict) -> str:
    try:
        fraction = float(str(report["production_rollout"]["value"]).strip())
    except ValueError:
        return f"the rollout fraction {report['production_rollout']['value']}"
    if fraction >= 1:
        return "all users"
    return f"{fraction * 100:g}% of users at first (a person raises the share in Play Console)"


def _android_notes(mode: str, automatic_mode: str, report: dict) -> list:
    """Where Play differs from the App Store, said plainly instead of failing silently.

    mode is the saved deploy mode, automatic_mode what an automatic release runs after the push rule.
    """
    notes = []
    if mode in config.REVIEW_MODES and not _is_on(report["promote_closed_testing"]):
        notes.append("closed testing is off: a personal Play developer account gets production access only after a closed test "
                     "(12 testers for 14 days), so keep it on until production access is granted")
    is_manual_release = str(report["release_after_approval"]["value"]).strip() == "manual"
    if is_manual_release and automatic_mode != "store_submit":
        notes.append(f"release_after_approval is manual, but it changes only store_submit; an automatic release here runs "
                     f"{automatic_mode} (a manual run that picks store_submit uses it)")
    return notes


def _deploy_mode_with_layer(section: dict, platform: str, variables: dict,
                            source: str = CONFIG_FILE_NAME) -> tuple[str, str]:
    """(deploy mode, the layer it came from): file > repo variable > default."""
    variable_name = DEPLOY_MODE_VARIABLES[platform]
    if section.get("deploy_mode") is not None:
        mode, layer = str(section["deploy_mode"]).strip(), source
    elif variables.get(variable_name):
        mode, layer = variables[variable_name].strip(), f"repo variable {variable_name}"
    else:
        mode, layer = DEFAULT_DEPLOY_MODE, "default"
    return MODE_ALIASES.get(mode, mode), layer


def _layered(section: dict, key: str, default, source: str = CONFIG_FILE_NAME,
             variables: dict | None = None, variable_name: str | None = None) -> dict:
    """{value, layer}: the file (or personal default), then the repo variable when one sits under the key, then the default."""
    if key in section:
        return {"value": section[key], "layer": source}
    if variable_name and (variables or {}).get(variable_name):
        return {"value": variables[variable_name].strip(), "layer": f"repo variable {variable_name}"}
    return {"value": default, "layer": "default"}


def _whats_new(data: dict, source: str = CONFIG_FILE_NAME) -> dict:
    try:
        text = config.fixed_whats_new_text(data)
    except config.ConfigError as error:
        return {"value": f"invalid: {error}", "layer": source}
    if text is None:
        return {"value": "taken from the changelog", "layer": "default"}
    return {"value": f"one fixed text: {text}", "layer": source}


# Personal default

def personal_config_path() -> Path:
    home = os.environ.get(PERSONAL_HOME_ENV)
    root = Path(home).expanduser() if home else Path.home() / PERSONAL_HOME_FOLDER
    return root / "config" / "config.json"


def load_user_config(path: Path) -> dict | None:
    """The whole user config, None when the file is missing. A BOM from a Windows editor is accepted."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, UnicodeDecodeError) as error:
        raise config.ConfigError(f"Cannot read the projectops user config {path}: {error}") from None
    if not isinstance(data, dict):
        raise config.ConfigError(f"The top level of the projectops user config {path} must be an object")
    return data


def personal_default(path: Path) -> dict | None:
    """github.changelog_deploy.store_defaults of the user config, checked like store-deploy.json; None when unset."""
    node = load_user_config(path)
    for key in PERSONAL_KEYS:
        if node is None:
            return None
        if not isinstance(node, dict):
            raise config.ConfigError(f"{'.'.join(PERSONAL_KEYS)} in {path}: '{key}' sits under a value that is not an object")
        node = node.get(key)
    if node is None:
        return None
    if not isinstance(node, dict):
        raise config.ConfigError(f"{'.'.join(PERSONAL_KEYS)} in {path} must be an object shaped like store-deploy.json")
    try:
        validate(node)
    except config.ConfigError as error:
        raise config.ConfigError(f"personal default ({'.'.join(PERSONAL_KEYS)} in {path}): {error}") from None
    return node


def validate(data: dict | None) -> None:
    for platform in config.PLATFORMS:
        config.resolve(data, platform)
    config.fixed_whats_new_text(data)


def has_store_setting(data: dict | None) -> bool:
    """True when the repo file sets anything for a store; a missing file or one with only comments sets nothing."""
    return any((data or {}).get(section) for section in STORE_SECTIONS)


def personal_state(repo_data: dict | None, path: Path, is_used: bool = True) -> dict:
    """{status, file, data}. status: off (not looked at), none (no personal default), ignored (the repo has its own
    store setting and wins), pending (the repo has no store setting, so the personal default is the one to record)."""
    if not is_used:
        return {"status": "off", "file": str(path), "data": None}
    if has_store_setting(repo_data):
        try:
            is_set = personal_default(path) is not None
        except config.ConfigError:  # an unreadable personal default is not used here either, so it does not block show or set
            is_set = True
        return {"status": "ignored" if is_set else "none", "file": str(path), "data": None}
    personal = personal_default(path)
    return {"status": "pending" if personal else "none", "file": str(path), "data": personal}


def store_sections(data: dict) -> dict:
    return {section: json.loads(json.dumps(data[section])) for section in STORE_SECTIONS if data.get(section)}


def _unrecorded_personal_text(state: dict) -> str:
    """Notice of `set` in a repo with no store setting: the personal keys it does not write, and how to record them."""
    lines = [f"Only this change is written. This repo has no store setting yet, and your personal default "
             f"({'.'.join(PERSONAL_KEYS)} in {state['file']}) is not written with it:"]
    for section, values in store_sections(state["data"]).items():
        entries = values.items() if isinstance(values, dict) else []
        lines += [f"  {section}.{key}: {value!r}" for key, value in entries]
    lines.append("To keep it too, run store_deploy_config.py adopt --apply before this change: "
                 "adopt records nothing once the repo has its own store setting.")
    return "\n".join(lines)


def render_show(report: dict) -> str:
    lines = []
    for platform, info in report.items():
        lines.append(f"[{platform}] {info['automatic_release']}")
        for key, entry in info.items():
            if isinstance(entry, dict) and "layer" in entry:
                lines.append(f"  {key}: {entry['value']}   (from {entry['layer']})")
        lines += [f"  note: {note}" for note in info["notes"]]
        lines.append(f"  {info['manual_run']}")
    return "\n".join(lines)


def render_personal(state: dict, personal_report: dict | None) -> str:
    """The personal default block of show: empty when there is none or it was not looked at."""
    where = f"{'.'.join(PERSONAL_KEYS)} in {state['file']}"
    if state["status"] == "ignored":
        return f"Personal default ({where}): not used, this repo has its own store setting and the repo setting wins."
    if state["status"] != "pending":
        return ""
    lines = [f"Personal default ({where}): this repo has no store setting yet, so a release run now still uses the lines "
             "above. Record the personal default with: store_deploy_config.py adopt --apply",
             "Once recorded:"]
    for platform, info in (personal_report or {}).items():
        lines.append(f"[{platform}] {info['automatic_release']}")
        for key, entry in info.items():
            if isinstance(entry, dict) and entry.get("layer") == PERSONAL_LAYER:
                lines.append(f"  {key}: {entry['value']}   (from {PERSONAL_LAYER})")
        lines += [f"  note: {note}" for note in info["notes"]]
    return "\n".join(lines)


# Check

def dispatch_input_defaults(workflow_text: str) -> dict:
    """{input name: default text} of the workflow_dispatch inputs (comment lines ignored; no YAML parser: heredocs break strict ones)."""
    lines = [line for line in workflow_text.split("\n") if not re.match(r"^\s*#", line)]
    defaults: dict = {}
    dispatch_indent = inputs_indent = input_indent = None
    current = None
    for line in lines:
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        stripped = line.strip()
        if dispatch_indent is None:
            if stripped == "workflow_dispatch:":
                dispatch_indent = indent
            continue
        if indent <= dispatch_indent:
            break
        if inputs_indent is None:
            if stripped == "inputs:":
                inputs_indent = indent
            continue
        if indent <= inputs_indent:
            break
        if input_indent is None:
            input_indent = indent
        if indent == input_indent:
            current = stripped[:-1] if stripped.endswith(":") else None
            continue
        matched = re.match(r"^default:\s*(.*?)\s*$", stripped)
        if matched and current and current not in defaults and indent == input_indent + 2:
            defaults[current] = matched.group(1).strip("\"'")
    return defaults


def platform_of_workflow(workflow_text: str) -> str | None:
    """android or ios by the resolve step the workflow runs, None for a workflow that does not read the file."""
    matched = re.search(r"store_deploy_config\.py\s+resolve\s+--platform\s+(android|ios)", workflow_text)
    return matched.group(1) if matched else None


def check(data: dict | None, workflows: dict, variables: dict) -> dict:
    """{ok, problems, warnings} for the automatic path. workflows: {file name: text}."""
    problems, warnings = [], []
    for platform in config.PLATFORMS:
        try:
            config.resolve(data, platform)
        except config.ConfigError as error:
            problems.append(f"store-deploy.json: {error}")
    try:
        config.fixed_whats_new_text(data)
    except config.ConfigError as error:
        problems.append(f"store-deploy.json: {error}")
    for name, text in sorted(workflows.items()):
        platform = platform_of_workflow(text)
        if platform is None:
            continue
        defaults = dispatch_input_defaults(text)
        for input_name in CHOICE_INPUTS:
            value = defaults.get(input_name)
            if value not in (None, "", config.NO_MANUAL_CHOICE):
                problems.append(_override_problem(data, platform, name, input_name, value))
        problems += _missing_input_envs(data, platform, name, text, defaults)
        is_waiting = platform == "android" and ((data or {}).get("android") or {}).get(config.WAIT_FOR_REVIEW_KEY) is True
        if is_waiting and "play_review_gate.py" not in text:
            problems.append(f"{name}: store-deploy.json sets android.{config.WAIT_FOR_REVIEW_KEY}, but this workflow never "
                            "runs play_review_gate.py, so it still uploads. Update the workflow from the template")
    for platform in config.PLATFORMS:
        warnings += [f"{platform}: {note}" for note in _describe_platform(data or {}, platform, variables)["notes"]]
    return {"ok": not problems, "problems": problems, "warnings": warnings}


def _missing_input_envs(data: dict | None, platform: str, workflow_name: str, text: str, defaults: dict) -> list:
    """A key the file sets whose run input the resolve step never receives: the file would beat a person's pick."""
    section = (data or {}).get(platform) if isinstance((data or {}).get(platform), dict) else {}
    problems = []
    for key, (input_name, env_name) in RESOLVE_INPUT_ENVS.items():
        if section.get(key) is not None and input_name in defaults and env_name not in text:
            problems.append(f"{workflow_name}: store-deploy.json sets {platform}.{key}, but the resolve step does not pass "
                            f"{env_name}, so a manual run that picks {input_name} is overridden by the file. "
                            "Update the workflow from the template")
    return problems


def _override_problem(data: dict | None, platform: str, workflow_name: str, input_name: str, value: str) -> str:
    """One line: a workflow woken with no inputs gets this default, and it wins over the file or the repo variable."""
    section = (data or {}).get(platform) if isinstance((data or {}).get(platform), dict) else {}
    config_key = INPUT_CONFIG_KEYS.get(input_name)
    if config_key is not None and section.get(config_key) is not None:
        tail = f"which wins over {platform}.{config_key}={section[config_key]} in store-deploy.json"
    else:
        tail = "which wins over store-deploy.json and the repo variable"
    return (f"{workflow_name}: input {input_name} defaults to '{value}', so a workflow woken with no inputs (an automatic release) "
            f"runs with {value}, {tail}. Make the default '{config.NO_MANUAL_CHOICE}' and treat it as no choice")


# Set

def set_switch(data: dict | None, platform: str, key: str, raw_value: str) -> tuple[dict, str]:
    """(new data, change lines); ConfigError for an unknown switch, a bad value or a combination the checks refuse."""
    new_data = json.loads(json.dumps(data or {}))
    if platform == WHATS_NEW_PLATFORM_WORD and key in WHATS_NEW_KEYS:
        section_name, field = key.split(".")
        section = new_data.setdefault(section_name, {})
        before = section.get(field)
        section[field] = _typed(key, raw_value, is_boolean=(field == "fixed"))
        change = f"{key}: {before!r} -> {section[field]!r}"
    elif platform in config.PLATFORMS and key == TRACK_KEY:
        change = _set_track(new_data, platform, raw_value)
    elif platform in config.PLATFORMS and key in BOOLEAN_KEYS + NUMBER_KEYS + TEXT_KEYS:
        section = new_data.setdefault(platform, {})
        before = section.get(key)
        section[key] = _typed(key, raw_value, is_boolean=key in BOOLEAN_KEYS, is_number=key in NUMBER_KEYS)
        change = f"{platform}.{key}: {before!r} -> {section[key]!r}"
    else:
        raise config.ConfigError(
            f"'{platform} {key}' is not a switch. Platforms: {', '.join(config.PLATFORMS)}; keys: "
            f"{', '.join(BOOLEAN_KEYS + NUMBER_KEYS + TEXT_KEYS + (TRACK_KEY,))}; for the store text use: {WHATS_NEW_PLATFORM_WORD} "
            f"{' | '.join(WHATS_NEW_KEYS)}")
    validate(new_data)
    return new_data, change


def _set_track(new_data: dict, platform: str, raw_value: str) -> str:
    """`track internal|closed|open`: the testing tracks an Android release reaches, with production left to a manual run."""
    if platform != "android":
        raise config.ConfigError("track is for android only; iOS goes through TestFlight: "
                                 "set ios deploy_mode store_only | store_prepare | store_submit")
    word = raw_value.strip().lower().replace("_", " ").removesuffix(" testing").strip()
    if word == "production":
        raise config.ConfigError("track production is not a track switch: production is chosen with deploy_mode, "
                                 "set android deploy_mode store_prepare (a draft a person starts) or store_submit "
                                 "(sent for Play review); add auto_submit_on_push true for every release")
    if word not in TRACK_WORDS:
        raise config.ConfigError(f"track must be one of {' | '.join(TRACK_WORDS)} (got: {raw_value}). internal = internal testing "
                                 "only, closed = internal and closed testing, open = internal, closed and open testing")
    promote_closed, promote_open = TRACK_WORDS[word]
    section = new_data.setdefault("android", {})
    lines = []
    for key, value in (("deploy_mode", DEFAULT_DEPLOY_MODE), ("promote_closed_testing", promote_closed),
                       ("promote_open_testing", promote_open)):
        before = section.get(key)
        section[key] = value
        lines.append(f"android.{key}: {before!r} -> {value!r}" + ("   (unchanged)" if before == value else ""))
    return "\n".join(lines)


def _rollout_value(raw_value: str) -> str:
    """production_rollout as stored ("0.1", "1.0") from 0.1, 10%, 10 percent or full."""
    text = raw_value.strip().lower()
    if text in FULL_ROLLOUT_WORDS:
        return DEFAULT_PRODUCTION_ROLLOUT
    is_percent = text.endswith("%") or text.endswith("percent")
    number = text.removesuffix("%").removesuffix("percent").strip()
    try:
        value = float(number)
    except ValueError:
        raise config.ConfigError(f"production_rollout must be a fraction such as 0.1 or 1.0, a percent such as 10%, "
                                 f"or full (got: {raw_value})") from None
    fraction = value / 100 if is_percent else value
    if not 0 < fraction <= 1:
        hint = f"; for a percent write {number}%" if not is_percent and 1 < value <= 100 else ""
        raise config.ConfigError(f"production_rollout {raw_value} is out of range: it must be above 0 and at most 1.0 "
                                 f"(100%){hint}")
    text = f"{fraction:.4f}".rstrip("0")
    if fraction < 1 and text.startswith("1"):
        raise config.ConfigError(f"production_rollout {raw_value} would round to a full rollout: use at most 99.99% or full")
    return text + "0" if text.endswith(".") else text


def _release_value(raw_value: str) -> str:
    word = raw_value.strip().lower()
    if word not in RELEASE_WORDS:
        raise config.ConfigError(f"release_after_approval must be auto (goes live when approved) or manual / by hand "
                                 f"(a person starts the rollout in Play Console) (got: {raw_value})")
    return RELEASE_WORDS[word]


def _typed(key: str, raw_value: str, is_boolean: bool = False, is_number: bool = False):
    if key == "production_rollout":
        return _rollout_value(raw_value)
    if key == "release_after_approval":
        return _release_value(raw_value)
    text = raw_value.strip()
    if is_boolean:
        if text.lower() not in ("true", "false"):
            raise config.ConfigError(f"{key} must be true or false (got: {raw_value})")
        return text.lower() == "true"
    if is_number:
        try:
            return float(text) if "." in text else int(text)
        except ValueError:
            raise config.ConfigError(f"{key} must be a number (got: {raw_value})") from None
    return text


# Command line

def add_subcommands(subparsers, default_path: str) -> None:
    show = subparsers.add_parser("show", help="What an automatic release does, and where each value comes from (read-only)")
    check_parser = subparsers.add_parser("check", help="Simulate an automatic release and fail when something would override the file")
    for parser in (show, check_parser):
        parser.add_argument("--file", default=default_path)
        parser.add_argument("--variable", action="append", default=[], metavar="NAME=VALUE",
                            help="a repo variable you know (IOS_DEPLOY_MODE, ANDROID_DEPLOY_MODE, STORE_RELEASE_MODE, "
                                 "ANDROID_PRODUCTION_ROLLOUT, ANDROID_PROMOTE_TO_CLOSED_TESTING, ANDROID_PROMOTE_TO_OPEN_TESTING)")
        parser.add_argument("--json", action="store_true")
    show.add_argument("--platform", choices=config.PLATFORMS)
    check_parser.add_argument("--workflows", default=WORKFLOW_DIR)
    setter = subparsers.add_parser("set", help="Change one switch: prints the change, writes only with --apply")
    setter.add_argument("platform", help=f"android, ios, or {WHATS_NEW_PLATFORM_WORD} for whats_new.*")
    setter.add_argument("key")
    setter.add_argument("value")
    setter.add_argument("--file", default=default_path)
    setter.add_argument("--apply", action="store_true", help="write the file (without it the change is only shown)")
    setter.add_argument("--personal", action="store_true",
                        help="change the personal default in the projectops user config instead of the repo file")
    adopt = subparsers.add_parser("adopt", help="Record the personal default in a repo that has no store setting yet")
    adopt.add_argument("--file", default=default_path)
    adopt.add_argument("--apply", action="store_true", help="write the file (without it the change is only shown)")
    for parser in (show, setter, adopt):
        parser.add_argument("--personal-file", default=None, metavar="PATH",
                            help="the projectops user config (default: $PROJECTOPS_HOME or ~/.projectops, then config/config.json)")
    for parser in (show, setter):
        parser.add_argument("--no-personal", action="store_true", help="leave the personal default out")


def run(args) -> int:
    try:
        data = config.load(args.file)
        if args.cmd == "set":
            return _run_set(args, data)
        if args.cmd == "adopt":
            return _run_adopt(args, data)
        variables = dict(entry.split("=", 1) for entry in args.variable if "=" in entry)
        if args.cmd == "show":
            return _run_show(args, data, variables)
        return _run_check(args, data, variables)
    except config.ConfigError as error:
        print(f"error: {error}")
        return 1


def _personal_path(args) -> Path:
    return Path(args.personal_file).expanduser() if getattr(args, "personal_file", None) else personal_config_path()


def _run_show(args, data: dict | None, variables: dict) -> int:
    report = describe(data, variables)
    state = personal_state(data, _personal_path(args), not args.no_personal)
    personal_report = describe(state["data"], variables, PERSONAL_LAYER) if state["status"] == "pending" else None
    if args.platform:
        report = {args.platform: report[args.platform]}
        personal_report = {args.platform: personal_report[args.platform]} if personal_report else None
    if args.json:
        if state["status"] in ("pending", "ignored"):
            report = {**report, "personal_default": {"status": state["status"], "file": state["file"],
                                                     "platforms": personal_report}}
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    personal_text = render_personal(state, personal_report)
    print(render_show(report) + (f"\n{personal_text}" if personal_text else ""))
    return 0


def _run_check(args, data: dict | None, variables: dict) -> int:
    workflows = {path.name: path.read_text(encoding="utf-8", errors="replace")
                 for pattern in ("*.yaml", "*.yml") for path in sorted(Path(args.workflows).glob(pattern))}
    result = check(data, workflows, variables)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print("OK: an automatic release follows store-deploy.json" if result["ok"]
              else "PROBLEM: something would override store-deploy.json")
        for line in result["problems"]:
            print(f"  problem: {line}")
        for line in result["warnings"]:
            print(f"  warning: {line}")
    return 0 if result["ok"] else 1


def _run_set(args, data: dict | None) -> int:
    if args.personal:
        return _run_set_personal(args)
    state = personal_state(data, _personal_path(args), not args.no_personal)
    new_data, change = set_switch(data, args.platform, args.key, args.value)
    print(change)
    if state["status"] == "pending":
        print(_unrecorded_personal_text(state))
    if not args.apply:
        print("Not written. Run the same command with --apply after the person agrees.")
        return 0
    _write_json(Path(args.file), new_data)
    print(f"Written to {args.file}")
    return 0


def _run_set_personal(args) -> int:
    """Change one switch of the personal default; the rest of the user config is kept as it is."""
    path = _personal_path(args)
    whole = load_user_config(path) or {}
    current = personal_default(path) or {}
    new_section, change = set_switch(current, args.platform, args.key, args.value)
    print(f"personal default: {change}" if "\n" not in change else "personal default:\n" + change)
    print("A repo that already has its own store-deploy.json keeps it; the personal default goes to repos with no store setting.")
    if not args.apply:
        print("Not written. Run the same command with --apply after the person agrees.")
        return 0
    node = whole
    for key in PERSONAL_KEYS[:-1]:
        node = node.setdefault(key, {})
    node[PERSONAL_KEYS[-1]] = new_section
    _write_json(path, whole, is_private=True)
    print(f"Written to {path} ({'.'.join(PERSONAL_KEYS)})")
    return 0


def _run_adopt(args, data: dict | None) -> int:
    path = _personal_path(args)
    where = f"{'.'.join(PERSONAL_KEYS)} in {path}"
    if has_store_setting(data):
        print(f"This repo already has its own store setting in {args.file}; it wins over the personal default, "
              "so nothing is recorded.")
        return 0
    personal = personal_default(path)
    if not personal:
        print(f"No personal default ({where}); nothing to record. The repo keeps the defaults.")
        return 0
    new_data = {**(data or {}), **store_sections(personal)}
    validate(new_data)
    for platform, info in describe(new_data, {}).items():
        print(f"[{platform}] {info['automatic_release']}")
    print(f"Records your personal default ({where}) in {args.file}:")
    print(json.dumps(store_sections(personal), indent=2, ensure_ascii=False))
    if not args.apply:
        print("Not written. Run the same command with --apply to record it.")
        return 0
    _write_json(Path(args.file), new_data)
    print(f"Written to {args.file}")
    return 0


def _write_json(path: Path, data: dict, is_private: bool = False) -> None:
    """Write through a file next to the target, so a failed write never leaves half a file. The user config stays 0600."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if is_private:
        os.chmod(temporary, 0o600)
    elif path.exists():
        os.chmod(temporary, path.stat().st_mode & 0o777)
    os.replace(temporary, path)
