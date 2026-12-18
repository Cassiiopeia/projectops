#!/usr/bin/env python3
"""Store release switchboard: show, check and set the switches of .github/config/store-deploy.json — stdlib only.

Called through store_deploy_config.py (show | check | set), so a person or an agent reads and changes the store
release behavior in one place and learns what an automatic release will do before it happens.

  show   what an automatic release does per platform, and which layer each value came from
         (manual run input > config file > repo variable > default). Repo variables are not readable from a checkout:
         pass the ones you know with --variable NAME=VALUE
  check  simulate the real automatic path (a workflow woken with no inputs, GitHub fills each input's default)
         and fail when a workflow default or a config error would change what the file says
  set    change one switch, print the change, write only with --apply; an invalid value or combination is refused

Output: plain words by default, one JSON object with --json.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import store_deploy_config as config

COMMANDS = ("show", "check", "set")
CONFIG_FILE_NAME = Path(config.DEFAULT_PATH).name
WORKFLOW_DIR = ".github/workflows"
# Repo variable that sets the deploy mode when the file does not
DEPLOY_MODE_VARIABLES = {"android": "ANDROID_DEPLOY_MODE", "ios": "IOS_DEPLOY_MODE"}
STORE_RELEASE_MODE_VARIABLE = "STORE_RELEASE_MODE"
DEFAULT_DEPLOY_MODE = "store_only"
# Workflow inputs that carry a store setting: left at default they must mean "no choice" so the file and the variables decide
CHOICE_INPUTS = ("deploy_mode", "promote_to_closed_testing", "promote_to_open_testing", "store_release_mode", "store_review")
# Input > the store-deploy.json key it would override (None: only a repo variable or the default sits under it)
INPUT_CONFIG_KEYS = {"deploy_mode": "deploy_mode", "promote_to_closed_testing": "promote_closed_testing"}
# Keys `set` may change in a platform section, by value shape
BOOLEAN_KEYS = ("auto_submit_on_push", "promote_closed_testing")
NUMBER_KEYS = ("review_cooldown_hours",)
TEXT_KEYS = ("deploy_mode", "production_rollout")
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


# Show

def describe(data: dict | None, variables: dict) -> dict:
    """{platform: {deploy_mode: {value, layer}, automatic_release: words, ...}} for both platforms."""
    return {platform: _describe_platform(data or {}, platform, variables) for platform in config.PLATFORMS}


def _describe_platform(data: dict, platform: str, variables: dict) -> dict:
    section = data.get(platform) if isinstance(data.get(platform), dict) else {}
    mode, layer = _deploy_mode_with_layer(section, platform, variables)
    is_auto_submit = section.get("auto_submit_on_push") is True
    is_review_mode = mode in config.REVIEW_MODES
    automatic_mode = mode if (not is_review_mode or is_auto_submit) else DEFAULT_DEPLOY_MODE
    effect = MODE_EFFECT[platform].get(automatic_mode, f"runs with the unknown mode {mode}")
    notes = []
    if is_review_mode and not is_auto_submit:
        notes.append(f"deploy_mode is {mode}, but an automatic release stops at store_only: set auto_submit_on_push to true "
                     "to let it go on, or pick deploy_mode in a manual run")
    if is_auto_submit and not is_review_mode:
        notes.append("auto_submit_on_push is true but deploy_mode is store_only, so nothing is submitted")
    report = {"deploy_mode": {"value": mode, "layer": layer},
              "auto_submit_on_push": _layered(section, "auto_submit_on_push", False),
              "automatic_release": f"An automatic release {effect}.",
              "manual_run": "A manual run uses the deploy_mode picked in Actions; left at default it follows the lines above.",
              "notes": notes}
    if platform == "android":
        report["production_rollout"] = _layered(section, "production_rollout", DEFAULT_PRODUCTION_ROLLOUT)
        report["promote_closed_testing"] = _layered(section, "promote_closed_testing", True)
        report["review_cooldown_hours"] = _layered(section, "review_cooldown_hours", config.DEFAULT_REVIEW_COOLDOWN_HOURS)
    else:
        variable = variables.get(STORE_RELEASE_MODE_VARIABLE)
        report["release_after_approval"] = {"value": variable or DEFAULT_RELEASE_AFTER_APPROVAL,
                                            "layer": f"repo variable {STORE_RELEASE_MODE_VARIABLE}" if variable else "default"}
    report["whats_new"] = _whats_new(data)
    return report


def _deploy_mode_with_layer(section: dict, platform: str, variables: dict) -> tuple[str, str]:
    """(deploy mode, the layer it came from): file > repo variable > default."""
    variable_name = DEPLOY_MODE_VARIABLES[platform]
    if section.get("deploy_mode") is not None:
        mode, layer = str(section["deploy_mode"]).strip(), CONFIG_FILE_NAME
    elif variables.get(variable_name):
        mode, layer = variables[variable_name].strip(), f"repo variable {variable_name}"
    else:
        mode, layer = DEFAULT_DEPLOY_MODE, "default"
    return MODE_ALIASES.get(mode, mode), layer


def _layered(section: dict, key: str, default) -> dict:
    file_name = CONFIG_FILE_NAME
    return {"value": section[key], "layer": file_name} if key in section else {"value": default, "layer": "default"}


def _whats_new(data: dict) -> dict:
    try:
        text = config.fixed_whats_new_text(data)
    except config.ConfigError as error:
        return {"value": f"invalid: {error}", "layer": CONFIG_FILE_NAME}
    if text is None:
        return {"value": "taken from the changelog", "layer": "default"}
    return {"value": f"one fixed text: {text}", "layer": CONFIG_FILE_NAME}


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
    for platform in config.PLATFORMS:
        warnings += [f"{platform}: {note}" for note in _describe_platform(data or {}, platform, variables)["notes"]]
    return {"ok": not problems, "problems": problems, "warnings": warnings}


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
    """(new data, change line); ConfigError for an unknown switch, a bad value or a combination the checks refuse."""
    new_data = json.loads(json.dumps(data or {}))
    if platform == WHATS_NEW_PLATFORM_WORD and key in WHATS_NEW_KEYS:
        section_name, field = key.split(".")
        section = new_data.setdefault(section_name, {})
        before = section.get(field)
        section[field] = _typed(key, raw_value, is_boolean=(field == "fixed"))
        change = f"{key}: {before!r} -> {section[field]!r}"
    elif platform in config.PLATFORMS and key in BOOLEAN_KEYS + NUMBER_KEYS + TEXT_KEYS:
        section = new_data.setdefault(platform, {})
        before = section.get(key)
        section[key] = _typed(key, raw_value, is_boolean=key in BOOLEAN_KEYS, is_number=key in NUMBER_KEYS)
        change = f"{platform}.{key}: {before!r} -> {section[key]!r}"
    else:
        raise config.ConfigError(
            f"'{platform} {key}' is not a switch. Platforms: {', '.join(config.PLATFORMS)}; keys: "
            f"{', '.join(BOOLEAN_KEYS + NUMBER_KEYS + TEXT_KEYS)}; for the store text use: {WHATS_NEW_PLATFORM_WORD} "
            f"{' | '.join(WHATS_NEW_KEYS)}")
    for each in config.PLATFORMS:
        config.resolve(new_data, each)
    config.fixed_whats_new_text(new_data)
    return new_data, change


def _typed(key: str, raw_value: str, is_boolean: bool = False, is_number: bool = False):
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
                            help="a repo variable you know (IOS_DEPLOY_MODE, ANDROID_DEPLOY_MODE, STORE_RELEASE_MODE)")
        parser.add_argument("--json", action="store_true")
    show.add_argument("--platform", choices=config.PLATFORMS)
    check_parser.add_argument("--workflows", default=WORKFLOW_DIR)
    setter = subparsers.add_parser("set", help="Change one switch: prints the change, writes only with --apply")
    setter.add_argument("platform", help=f"android, ios, or {WHATS_NEW_PLATFORM_WORD} for whats_new.*")
    setter.add_argument("key")
    setter.add_argument("value")
    setter.add_argument("--file", default=default_path)
    setter.add_argument("--apply", action="store_true", help="write the file (without it the change is only shown)")


def run(args) -> int:
    try:
        data = config.load(args.file)
        if args.cmd == "set":
            return _run_set(args, data)
        variables = dict(entry.split("=", 1) for entry in args.variable if "=" in entry)
        if args.cmd == "show":
            return _run_show(args, data, variables)
        return _run_check(args, data, variables)
    except config.ConfigError as error:
        print(f"error: {error}")
        return 1


def _run_show(args, data: dict | None, variables: dict) -> int:
    report = describe(data, variables)
    if args.platform:
        report = {args.platform: report[args.platform]}
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else render_show(report))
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
    new_data, change = set_switch(data, args.platform, args.key, args.value)
    print(change)
    if not args.apply:
        print("Not written. Run the same command with --apply after the person agrees.")
        return 0
    Path(args.file).parent.mkdir(parents=True, exist_ok=True)
    Path(args.file).write_text(json.dumps(new_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Written to {args.file}")
    return 0
