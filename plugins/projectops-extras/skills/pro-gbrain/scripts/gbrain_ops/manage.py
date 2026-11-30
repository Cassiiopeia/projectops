"""Management actions delegated to the official GBrain CLI: plan by default, explicit target and effects"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

from . import claude_profiles, common, context, credentials, harnesses, pro_brain, profile_wiring, runtime


def required(args, field):
    value = getattr(args, field, None)
    if not value:
        raise common.StepError("missing_option", f"--{field.replace('_', '-')} is required", "manage --help")
    return value


def cmd_manage(args):
    return HANDLERS[args.action](args)


def doctor(args):
    env, _ = runtime.environment(args)
    binary = runtime.executable(env)
    result = {"ok": True, "code": "inventory", "executable": binary, "engine": runtime.engine(args) if binary else None,
              "credentials": credentials.list_credential_names(), "harnesses": {}, "automation": None,
              "summary": "installation, engine, harness and automation are separate checks"}
    if binary:
        result["version"] = runtime.run(["--version"], args)
        for name, adapter in harnesses.ADAPTERS.items():
            result["harnesses"][name] = _harness_inventory(adapter, args)
        result["harnesses"]["claude-code"] = _hosted_preview(result["harnesses"]["claude-code"])
        result["automation"] = runtime.run(["autopilot", "--status", "--json"], args)
        if args.probe:
            result["health"] = runtime.run(["doctor", "--fast", "--json"], args, timeout=120)
    from . import triggers
    try:
        result["project"] = triggers.inspect(Path(args.repo or ".").resolve())
    except common.StepError as error:
        if error.code != "not_a_repo":
            raise
        result["project"] = {"code": "not_a_repo", "next": "pass --repo to inspect project policy"}
    if result["harnesses"]:
        result["harness_targets"] = summarize_harness_targets(result["harnesses"])
    # Existing runners first: a second scheduler for the same brain duplicates maintenance
    result["existing_runners"] = detect_existing_runners()
    # Every Claude Code profile on this machine, not only the one this process runs in (#1286)
    result["claude_profiles"] = profile_wiring.inventory()
    result["next_steps"] = recommend_next_steps(result) + profile_wiring.next_steps(result["claude_profiles"])
    return result


def _harness_inventory(adapter, args) -> dict:
    """Official harness: setup preview. Bridge: its status, plus official_available once GBrain wires it itself"""
    if adapter.official:
        env, _ = runtime.environment(args)
        preview = runtime.run(["setup", adapter.name, "--dry-run", "--json", *runtime.setup_launcher_arguments(env, is_msys_form_allowed=True)], args)
        if runtime.is_launcher_unresolved(preview):
            return _wiring_without_setup(adapter.name, env)
        return preview
    support = harnesses.official_support(adapter, args)
    return {**adapter.status(args), "official_available": support["supported"], "official_name": support["name"]}


def _wiring_without_setup(target: str, env: dict) -> dict:
    """setup cannot preview on this host: report the MCP entry (and Claude Code hooks) as written in the harness config"""
    if target == "claude-code":
        config_dir = env.get(claude_profiles.CONFIG_DIR_ENV)
        profile = claude_profiles.profile_for_folder(config_dir) if config_dir else claude_profiles.current_profile()
        entry = profile_wiring.personal_entry(profile)
        wiring = {"config": str(profile.user_config_file), "hook_events": sorted(claude_profiles.gbrain_hooks(profile))}
    else:
        codex_home = Path(env.get("CODEX_HOME") or common.home() / ".codex")
        entry = _codex_mcp_entry(codex_home / "config.toml")
        wiring = {"config": str(codex_home / "config.toml")}
    result = _launcher_unresolved(target, runtime.executable(env))
    if not entry:
        return {**result, "wiring": {**wiring, "mcp_entry": None}}
    described = claude_profiles.describe_entry(entry)
    brain = {"kind": "hosted" if profile_wiring.is_hosted(entry) else "local", **described}
    return {**result, "ok": True, "wiring": {**wiring, "mcp_entry": described},
            "result": {"target": {"brain": brain}, "steps": []},
            "summary": "wired (MCP entry found in the harness config); gbrain setup cannot preview on this host", "next": None}


def _codex_mcp_entry(config_file: Path) -> dict | None:
    """[mcp_servers.gbrain] of the Codex config.toml; None when absent or unreadable"""
    try:
        import tomllib
        data = tomllib.loads(config_file.read_text(encoding="utf-8"))
    except (ImportError, OSError, ValueError):
        return None
    entry = (data.get("mcp_servers") or {}).get(profile_wiring.PERSONAL_MCP_NAME)
    return entry if isinstance(entry, dict) else None


def _launcher_unresolved(target: str, launcher: str | None) -> dict:
    """gbrain setup refused the launcher: manual stdio registration with the native path"""
    serve = f'"{launcher or "gbrain"}" serve --surface starter --advertise verbs'
    manual = (f"claude mcp add --scope user gbrain -- {serve}" if target == "claude-code"
              else f'add [mcp_servers.gbrain] command = "{launcher or "gbrain"}", '
                   'args = ["serve", "--surface", "starter", "--advertise", "verbs"] to the Codex config.toml')
    return {"ok": False, "code": "harness_launcher_unresolved", "launcher": launcher,
            "summary": "gbrain setup cannot resolve its launcher on this host", "next": manual}


def _hosted_preview(preview: dict) -> dict:
    """setup refuses a profile already on a hosted brain: report it as wired (checked by MCP initialize), not as a failure"""
    data = preview.get("result")
    if preview.get("ok") or not isinstance(data, dict) or data.get("code") != profile_wiring.HOSTED_CONNECTION_CODE:
        return preview
    entry = profile_wiring.personal_entry(claude_profiles.current_profile())
    if not profile_wiring.is_hosted(entry):
        return preview
    check = profile_wiring.check_hosted_entry(entry)
    target = {"kind": "hosted", **claude_profiles.describe_entry(entry)}
    return {"ok": check["reachable"] is not False, "code": "hosted_connection", "check": check,
            "result": {"target": {"brain": target}, "steps": []},
            "summary": "this profile reads a hosted brain; gbrain's local health document does not apply, MCP initialize "
                       + ("answered" if check["reachable"] else "did not answer" if check["reachable"] is False else "was not tried"),
            "next": None if check["reachable"] is not False else "check the entry's URL and token (pro-brain doctor)"}


def detect_existing_runners() -> list[dict]:
    """Host schedulers that already mention gbrain: launchd plists, crontab lines, Windows tasks (read only)"""
    runners = []
    agents = common.home() / "Library" / "LaunchAgents"
    if agents.is_dir():
        runners += [{"kind": "launchd", "name": path.stem} for path in sorted(agents.glob("*.plist"))
                    if "gbrain" in path.read_text(encoding="utf-8", errors="replace").lower()]
    if os.name == "nt":
        command = ["schtasks", "/Query", "/FO", "CSV", "/NH"]
    elif shutil.which("crontab"):
        command = ["crontab", "-l"]
    else:
        return runners
    try:
        completed = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return runners + [{"kind": command[0], "name": "unknown"}]
    for line in (completed.stdout or "").splitlines():
        if "gbrain" in line.lower() and not line.lstrip().startswith("#"):
            name = line.split('","')[0].strip('"') if os.name == "nt" else line.strip()[:120]
            runners.append({"kind": "schtasks" if os.name == "nt" else "crontab", "name": name})
    return runners


def _harness_needs_setup(preview: dict | None) -> bool:
    """setup --dry-run or bridge status > True when wiring would write something; unknown shapes > False"""
    preview = preview or {}
    if preview.get("code") == "harness_launcher_unresolved":
        return not (preview.get("wiring") or {}).get("mcp_entry")
    if preview.get("code") == "bridge_status":
        return preview.get("official_available") or any(
            step.get("step") in ("add_mcp_entry", "write_extension")
            for profile in preview.get("profiles") or [] for step in profile.get("steps") or [])
    data = preview.get("result")
    if not isinstance(data, dict):
        return False
    return any(isinstance(step, dict) and step.get("action") == "write" for step in data.get("steps") or [])


def summarize_harness_targets(harnesses: dict) -> dict:
    """setup previews > brain each harness points at, plus whether they agree (unknown when a preview failed)"""
    targets = {}
    for name, preview in harnesses.items():
        data = (preview or {}).get("result")
        brain = (data.get("target") or {}).get("brain") if isinstance(data, dict) else None
        targets[name] = brain or "unknown"
    known = [json.dumps(value, sort_keys=True) for value in targets.values() if value != "unknown"]
    same = "unknown" if len(known) < len(targets) else len(set(known)) == 1
    return {"targets": targets, "same_brain": same}


def recommend_next_steps(inventory: dict) -> list[dict]:
    """doctor inventory > ordered setup steps: install > init > harness wiring > capture triggers"""
    steps = []
    if not inventory.get("executable"):
        return [{"step": "install", "command": "manage install", "why": "GBrain CLI is not installed"}]
    engine = inventory.get("engine") or {}
    if not engine.get("effective_engine") and not engine.get("thin_client"):
        steps.append({"step": "init", "command": "manage init --engine pglite",
                      "why": "no brain is initialized; PGlite needs no server or provider key"})
    for name, preview in (inventory.get("harnesses") or {}).items():
        if _harness_needs_setup(preview):
            steps.append({"step": "harness", "command": f"manage harness --harness {name}",
                          "why": f"{name} would get new GBrain wiring; review the preview first"})
    project = inventory.get("project") or {}
    if project.get("repo") and not project.get("enabled"):
        steps.append({"step": "triggers", "command": f"triggers --repo {project['repo']}",
                      "why": "project knowledge capture is not configured"})
    return steps


def install(args):
    env, _ = runtime.environment(args)
    if runtime.executable(env):
        return {"ok": True, "code": "already_installed", "executable": runtime.executable(env), "next": "manage doctor"}
    bun = shutil.which("bun", path=env.get("PATH"))
    # Official GitHub distribution only; the same-named npm package is unrelated
    argv = [bun or "bun", "install", "-g", "github:garrytan/gbrain#stable"]
    if not args.apply:
        return {"ok": True, "code": "plan", "argv": argv, "runtime_available": bool(bun),
                "effects": ["install the official GBrain CLI globally for this user"],
                "next": "install Bun from its official installer if missing; then manage install --apply --yes"}
    if not args.yes:
        raise common.StepError("needs_consent", "installation requires --yes", "manage install --apply --yes")
    if not bun:
        raise common.StepError("bun_missing", "Bun is required by the official GBrain distribution",
                               "install Bun from https://bun.sh, then retry manage install")
    code, output = common.run(argv, env=env, timeout=600)
    return {"ok": code == 0 and runtime.executable(env) is not None, "code": "installed" if code == 0 else "install_failed",
            "exit_code": code, "output": runtime.redact(output[-2000:]), "next": "manage doctor"}


def initialize(args):
    current = runtime.engine(args)
    if current.get("effective_engine"):
        return {"ok": True, "code": "already_initialized", "engine": current, "next": "manage harness --harness <name>"}
    argv = ["init", "--pglite", "--no-embedding", "--non-interactive", "--json"]
    if args.engine == "postgres":
        if not args.credential or args.credential_env != "GBRAIN_DATABASE_URL":
            raise common.StepError("database_credential_required", "Postgres needs a stored database URL credential",
                                   "use --credential NAME --credential-field FIELD --credential-env GBRAIN_DATABASE_URL")
        argv = ["init", "--prefer-postgres", "--no-embedding", "--non-interactive", "--json"]
    return runtime.plan_or_run(argv, args, effects=[f"initialize a new {args.engine} brain; preserve existing brains"])


def harness(args):
    """Official harnesses run gbrain setup; a bridge harness runs only while GBrain does not wire it itself"""
    adapter = harnesses.get(required(args, "harness"))
    if adapter.official:
        if args.remove:
            raise common.StepError("remove_unsupported", f"{adapter.label} wiring is owned by GBrain",
                                   "remove its entries with the harness's own MCP and hook settings")
        return _official_harness(args)
    support = harnesses.official_support(adapter, args)
    if support["code"] == "gbrain_missing":
        raise common.StepError("gbrain_missing", "GBrain is not installed or executable", "manage install")
    if args.remove or not support["supported"]:
        return adapter.remove(args) if args.remove else adapter.wire(args)
    # GBrain now wires this harness: retire the bridge (only what it wrote), then hand over to gbrain setup
    retired = adapter.remove(args)
    official = _official_harness(argparse.Namespace(**{**vars(args), "harness": support["name"]}))
    return {"ok": retired["ok"] and official.get("ok", False), "code": "official_handover",
            "official_name": support["name"], "bridge_removal": retired, "official": official,
            "summary": f"GBrain wires {support['name']} itself; the projectops bridge steps aside",
            "next": official.get("next") or retired.get("next")}


def _official_harness(args):
    """One profile (the current one), or every profile with --all-profiles / --config-dir"""
    if args.all_profiles or args.config_dir:
        return profile_wiring.harness_profiles(args, _run_setup)
    env, _ = runtime.environment(args)
    result = _run_setup(args, env)
    data = result.get("result")
    if args.harness == "claude-code" and isinstance(data, dict) and data.get("code") == profile_wiring.HOSTED_CONNECTION_CODE:
        # gbrain setup will not touch a hosted entry: check the read hooks instead of failing with no summary
        profile = claude_profiles.current_profile()
        profiles = claude_profiles.discover_profiles()
        plan = profile_wiring.plan_hosted(profile, profiles)
        if args.apply and plan["code"] == "plan":
            if not args.yes:
                raise common.StepError("needs_consent", "applying this plan requires --yes", "repeat with --apply --yes")
            plan = profile_wiring.apply_hosted(plan, profile, profiles)
        return {"ok": plan["code"] in ("up_to_date", "plan", "wired"), **plan,
                "next": "repeat with --apply --yes" if plan["code"] == "plan" and not args.apply else
                        "--all-profiles wires every Claude Code profile on this machine"}
    return result


def _run_setup(args, env: dict) -> dict:
    """gbrain setup for one harness with this environment (CLAUDE_CONFIG_DIR picks the profile): preview, then apply"""
    target = args.harness
    argv = ["setup", target, "--json", "--shape", "none", "--no-providers"]
    # GUI hosts inherit no PATH, so setup needs the launcher spelled out
    argv += runtime.setup_launcher_arguments(env)
    argv += ["--capture" if args.capture else "--no-capture"]
    if args.no_hooks:
        argv.append("--no-hooks")
    if args.source:
        argv += ["--source", args.source]
    preview = runtime.run([*argv, "--dry-run"], args, env=env)
    if runtime.is_launcher_unresolved(preview):
        # Launcher still refused (even in MSYS form on Windows): register the stdio server by hand instead
        return _launcher_unresolved(target, runtime.executable(env))
    if not preview["ok"] or not args.apply:
        return {**preview, "code": "plan" if preview["ok"] else preview["code"], "next": "review target; repeat with --apply --yes"}
    result = runtime.plan_or_run(argv, args, effects=[f"wire {target} MCP, selected hooks and instructions"], env=env)
    if result["ok"]:
        result["verification"] = runtime.run(["doctor", "--only", "harness_wiring", "--json"], args, env=env)
    return result


def _registered_source_ids(args) -> set[str] | None:
    """sources list --json > registered ids; None when the list cannot be read"""
    listing = runtime.run(["sources", "list", "--json"], args)
    data = listing.get("result")
    items = data.get("sources") if isinstance(data, dict) else data
    if not listing["ok"] or not isinstance(items, list):
        return None
    return {item.get("id") for item in items if isinstance(item, dict)}


def source(args):
    """Source status, or register one new git-backed source (never --force, never an existing id)"""
    if not args.path:
        return runtime.run(["sources", "status", *([args.source] if args.source else []), "--json"], args)
    source_id = required(args, "source")
    folder = Path(args.path).expanduser().resolve()
    if not (folder / ".git").exists():
        raise common.StepError("not_a_git_repo", "a source path must be a git repository with committed files",
                               "commit the documents first, then pass that repository as --path")
    registered = _registered_source_ids(args)
    if registered is None:
        raise common.StepError("sources_unreadable", "could not list existing sources", "manage doctor --probe")
    if source_id in registered:
        return {"ok": True, "code": "already_registered", "source": source_id,
                "next": f"manage ingest --source {source_id}"}
    result = runtime.plan_or_run(["sources", "add", source_id, "--path", str(folder), "--no-federated", "--json"], args,
                                 effects=[f"register source {source_id} reading committed files of {folder}"])
    result["next"] = f"manage ingest --source {source_id}" if args.apply else result["next"]
    return result


def ingest(args):
    source = required(args, "source")
    argv = ["sync", "--source", source, "--no-pull", "--json"]
    if not args.embedding:
        argv.append("--no-embed")
    preview = runtime.run([*argv, "--dry-run"], args)
    if not args.apply or not preview["ok"]:
        return {**preview, "code": "plan" if preview["ok"] else preview["code"]}
    return runtime.plan_or_run(argv, args, effects=[f"index committed documents from {source}"])


def search(args):
    argv = ["query" if args.semantic else "search", required(args, "query"), "--json"]
    if args.source:
        argv += ["--source-id", args.source]
    return runtime.run(argv, args)


def embeddings(args):
    model = required(args, "model")
    argv = ["embeddings", "enable", "--embedding-model", model, "--json"]
    if args.dimensions:
        argv += ["--embedding-dimensions", str(args.dimensions)]
    result = runtime.plan_or_run(argv, args, effects=["enable embedding provider; future calls may cost money",
                                                    "host-wide model: every brain mounted on this host shares it",
                                                    "model and vector compatibility are enforced by GBrain"])
    result["backfill"] = "manage embed --apply --yes"
    return result


def embed(args):
    """Backfill vectors for chunks queued after enablement (enablement alone embeds nothing)"""
    return runtime.plan_or_run(["embed", "--stale", "--json"], args,
                               effects=["embed stale chunks with the configured provider; paid providers bill per token"])


def publish(args):
    page = Path(required(args, "file")).expanduser().resolve()
    out = Path(required(args, "out")).expanduser().resolve()
    if not page.is_file():
        raise common.StepError("file_missing", "publication input is missing", "pass --file FILE")
    if out.exists():
        raise common.StepError("output_exists", "publication will not overwrite an existing file", "choose a new --out path")
    digest = hashlib.sha256(page.read_bytes()).hexdigest()
    if args.apply and args.content_sha != digest:
        raise common.StepError("content_changed", "review the exact content before publication", "run without --apply and pass its --content-sha")
    result = runtime.plan_or_run(["publish", str(page), "--out", str(out)], args,
                                effects=["create local shareable HTML; no upload or public URL", "review sensitive content; automatic stripping is not a guarantee"])
    result["content_sha"] = digest
    if args.apply and result["ok"]:
        result["ok"] = out.is_file() and out.stat().st_size > 0
        result["artifact"] = str(out)
        result["public_url"] = None
        result["revocation"] = "local artifact only; copies shared elsewhere cannot be remotely revoked"
    return result


def schedule(args):
    """Autopilot maintenance runner: status, install, uninstall, pause, resume (brain-wide, never --force)"""
    action = args.schedule_action
    if action == "status":
        return runtime.run(["autopilot", "--status", "--json"], args)
    if action == "uninstall":
        return runtime.plan_or_run(["autopilot", "--uninstall"], args, effects=["remove the installed maintenance daemon"])
    if action in ("pause", "resume"):
        return runtime.plan_or_run(["autopilot", action], args, effects=[f"{action} brain-wide maintenance cycles"])
    if not args.repo:
        raise common.StepError("missing_option", "select the brain repository for its maintenance daemon", "pass --repo PATH")
    # GBrain 0.60 has no Windows supervisor: install falls back to crontab and fails
    if os.name == "nt":
        raise common.StepError("windows_supervisor_unsupported", "GBrain autopilot cannot install a service on Windows",
                               "Task Scheduler at logon: schtasks /Create /SC ONLOGON /TN gbrain-autopilot "
                               "/TR \"gbrain autopilot --repo REPO\" (or run manage ingest on demand)")
    # PGlite holds a single-writer lock; a daemon would block every other writer, and --force is never passed
    engine_status = runtime.engine(args)
    if engine_status.get("effective_engine") == "pglite":
        raise common.StepError("pglite_single_writer", "a resident daemon on a PGlite brain locks out other writers",
                               "use Postgres for a scheduled runner, or run manage ingest on demand")
    argv = ["autopilot", "--install", "--repo", str(Path(args.repo).resolve()), "--no-inject"]
    if args.target:
        argv += ["--target", args.target]
    effects = ["install a persistent maintenance daemon under the host supervisor",
               "undo with manage schedule --schedule-action uninstall"]
    if engine_status.get("effective_engine") == "postgres":
        # A loopback Postgres is often an SSH tunnel to a server brain whose own scheduler this host cannot see
        effects.append("postgres brain: if the database is shared with a server, run maintenance there, not here")
    if not args.apply:
        # GBrain's own dry run names the supervisor and the files it would write
        return {**runtime.run([*argv, "--dry-run"], args), "code": "plan", "effects": effects,
                "next": "repeat with --apply --yes"}
    # autopilot --install has its own consent gate (persistent_install): --yes carries the user's approval
    return runtime.plan_or_run([*argv, "--yes"], args, effects=effects)


def note(args):
    repo = context.find_repo_root(Path(args.repo or ".").resolve())
    if args.file:
        if not args.apply or not args.yes:
            return {"ok": True, "code": "plan", "next": "repeat with --apply --yes to write to configured destinations"}
        return pro_brain.run_brain_cli(["write", "--note", str(Path(args.file).resolve())], repo)
    argv = ["collect", "--capture-mode", "manual"]
    if args.issue:
        argv += ["--issue", str(args.issue)]
    result = pro_brain.run_brain_cli(argv, repo)
    result["authoring"] = "synthesize verified facts and citations as a pro-brain note; then manage note --file FILE"
    return result


HANDLERS = {"doctor": doctor, "install": install, "init": initialize, "harness": harness, "source": source,
            "ingest": ingest,
            "search": search, "embeddings": embeddings, "embed": embed, "publish": publish, "schedule": schedule, "note": note}
