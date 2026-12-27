"""What every run command of orchestra_cli shares: find the run, language texts, config, and the refusal answer
ledger_commands and roster_commands build on this; the ledger and the roster themselves decide and refuse
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Callable, Optional, Union

from . import accounts, caller_identity, config, ledger, project, run_lookup, runtimes, seat, store, strings
from .leases import MAX_LEASE_MINUTES
from .refusal import Refusal

# Next step to offer for each refusal code
REFUSAL_NEXT_STEPS = {
    "next_no_worker": "orchestra_cli.py dispatch <task id> --session <agent id>",
    "next_many_tasks": "orchestra_cli.py next <task id> ... for one of them",
    "next_design_waiting": "orchestra_cli.py approve <task id>, or return it",
    "next_needs_task_fields": "give --kind and --scope",
    "unknown_flow": "use a flow from the list, or add yours to orchestra.flows in config.json",
    "flow_needs_issue": "give --issue <number>, or --flow none for a plain task",
    "flow_here_only": "drop --flow, or drop --machine / --on: flow steps run on this computer",
    "bad_issue": "orchestra_cli.py add ... --issue <URL or owner/repo#number>",
    "proof_missing": "post the result with its proof on the issue (a Result comment repeating the Done when lines), then verify again",
    "proof_unreadable": "check that the pro-github skill works (projectops_cli.py github issue-proof), then verify again",
    "not_lead": "orchestra_cli.py lead take (only the lead gives this command; --force when the lead is gone and asked for no "
                "successor). A lead whose session has no id of its own passes --term with the number lead take printed",
    "wrong_account": "stop here and tell the lead. The app provider used does not set its config folder, so it took the "
                     "daemon's; for the default account use a provider whose env sets CLAUDE_CONFIG_DIR to \"\" (empty, never "
                     "the folder path)",
    "lock_queued": "orchestra_cli.py lock wait <name> as a background command",
    "lock_taker_stopped": "this agent is marked as stopped at its usage limit; it takes no lock until the limit resets",
    "task_still_held": "orchestra_cli.py stop <task> first, then close-task; or wait until its lease ends",
    "already_closed": "orchestra_cli.py status",
    "not_lead_anymore": "stop acting as lead; only when the user asks you to lead again: orchestra_cli.py lead take --force",
    "lead_alive": "the lead was active a moment ago: tell the user who and since when (details), and only on their word run "
                  "lead take --force --reason '<why>'",
    "sensitive_text": "rewrite it without the secret, address or number",
    "text_too_long": "shorten it (details.max_characters), put the rest in a file and name the path",
    "bad_note_kind": "use one of the kinds in details.kinds",
    "lead_changed": "another session became the lead first: orchestra_cli.py status shows who; stop, or ask the user",
    "unknown_task": "orchestra_cli.py status",
    "unknown_kind": "use one of the kinds in details.kinds",
    "bad_title": "pass --title with a short description",
    "bad_scope": "pass --scope at least once, one path or folder inside the repo each (no absolute path, no ..; . is the whole repo)",
    "bad_dependencies": "pass --depends-on once per task id",
    "unknown_dependency": "orchestra_cli.py status (list the task ids), then pass existing ids to --depends-on",
    "already_claimed": "take another task, or wait for its owner to report",
    "not_claimable": "orchestra_cli.py status",
    "retries_exhausted": "ask the user how to go on (decisions), do not retry on your own",
    "dependencies_pending": "wait until those tasks are verified (reported is enough for a review task)",
    "scope_overlap": "details.conflicts use the same files: wait until they are verified, or give this task a --scope they do not "
                     "touch, or share the files: dispatch <task> --allow-overlap (also with --session), a worker's own claim "
                     "--allow-overlap. Never in the way: verify tasks, tasks of the same agent, agents in different registered worktrees",
    "bad_lease": f"pass --lease-minutes with a finite number above 0 and at most {MAX_LEASE_MINUTES}, "
                 "or leave it out for the default",
    "not_owner": "only the agent that claimed the task can do this; check --agent-id against orchestra_cli.py status",
    "not_active": "orchestra_cli.py status",
    "not_reported": "orchestra_cli.py status",
    "account_not_allowed": "this run may only use details.accounts: start the worker on one of them; only the user can change "
                           "that (orchestra_cli.py accounts --set)",
    "accounts_exhausted": "stop and ask the user (decide add): no account this run may use can take the work now; wait for a "
                          "reset, or they change the list (orchestra_cli.py accounts --set)",
    "account_unknown_on_machine": "do the task here, or ask the user to allow that machine by name: orchestra_cli.py accounts "
                                  "--set <the current list>,<details.machine>",
    "bad_points": "one point per line, each with its own number: '1: what to change'",
    "not_returnable": "return takes a reported or verified task, or a design; orchestra_cli.py status",
    "dependants_started": "work in details.dependants already builds on it: add a new task with the points instead",
    "return_unsupported": "a worker on another machine cannot be sent back: fail the task and dispatch it again with the points in the reason",
    "stop_and_decide": "go on one of three ways: verify <task> (accept it as it is), split <task> --tasks-file F (smaller parts), "
                       "or fail <task> --reason-file F and dispatch another worker",
    "answers_required": "report again with --answers-file: one line for each of details.unanswered, '1: done' or '1: not done - why'",
    "design_first": "this kind is design first: report <task> --design-file F (at most 20 lines) and wait for approve",
    "bad_design": "write 1 to details.max_lines lines",
    "not_designed": "only a task with a design that waits is approved; orchestra_cli.py status",
    "no_time_limit": "that task has no time limit; add --minutes sets one",
    "bad_minutes": "pass a number of minutes above 0",
    "bad_split": "two or more lines of 'title | scope, scope' (a path or folder inside the repo each)",
    "not_splittable": "a verified, cancelled or already split task is not cut; orchestra_cli.py status",
    "missing_files": "the worker reported files that are not there (details.files): return the task with that point",
    "identical_files": "the pictures in details.files are the same file: return the task, or verify with --allow-identical '<why>'",
    "seen_required": "open the files in details.files, then verify <task> --seen '<one line: what you looked at>'",
    "not_failable": "orchestra_cli.py status",
    "not_interruptible": "orchestra_cli.py status",
    "bad_resume": "use only transcript, worktree, diff_ref and checkpoint",
    "unknown_role": "no agent holds that role in this run yet; orchestra_cli.py status lists the roles that are set",
    "unknown_session": "that session is not bound to an agent; a worker binds its session with claim --session <id>",
    "unknown_agent": "name an agent id that is in the roster, or a role that has a holder",
    "unknown_parent": "pass --parent as an agent id or a bound session id of this run (orchestra_cli.py whois --session <id>)",
    "session_already_bound": "a session belongs to one agent: use this agent's own session id (details.agent_id owns it), "
                             "or leave --session out",
    "session_ended": "dispatch the task without --session, or name a session that still runs",
    "role_held": "the lead role changes hands only through lead take; register the child under another role name (e.g. worker)",
    "child_already_registered": "that agent already hangs under details.parent; register it there, or use another --id",
    "parent_cycle": "an agent cannot be its own ancestor: check --id against --parent",
    "bad_kind": "use one of the kinds in details.kinds",
    "bad_agent_id": "pass a non-empty agent id",
    "bad_role": "pass a role name of letters, digits, - and _ only (e.g. worker, reviewer-2)",
    "bad_session": "pass a non-empty session id",
    "bad_child": "pass the child as an object with id and kind",
    "bad_transcript": "pass the transcript as a file path",
    "bad_lease_until": "pass lease_until as an ISO 8601 time with its zone, e.g. 2026-12-06T10:00:00+00:00",
    "bad_agent_field": "role, runtime and profile are text",
    "unknown_account": "name accounts from details.known (or a saved machine name) and run the same command again",
    "unknown_profile": "use an alias usage-guard lists (usage_cli.py status), then orchestra_cli.py assign test",
    "bad_account_request": "dispatch <task> --profile <alias usage-guard lists> [--model <name>] (usage_cli.py status lists the aliases); "
                           "--session and another machine's task keep their own account",
    "bad_assign": "fix orchestra.assign or model_tiers in your config, then orchestra_cli.py assign test --kind <kind>",
    "assign_wait": "dispatch again after the reset; nothing is scheduled, so set your own reminder",
    "assign_ask": "ask the user who should do it (decide add), or change the assign entry",
    "repo_not_git": "pass --repo the folder of a git repository (a clone with its .git), or run init from inside it",
    "bad_unlimited_profiles": "fix orchestra.unlimited_profiles in your config.json (alias, agent, model, tiers of low, mid, top), "
                              "or answer it again with setup --answer unlimited_profiles=<agent>:<model>",
    "model_seats_full": "tell the user the summary; wait for a holder to report, or queue for a seat with orchestra_cli.py lock wait <name> as a background "
                        "command and dispatch when it returns (summary names it); never start the worker by hand",
    "no_usable_profile": "wait for a window to reset (usage_cli.py status shows when), fix a profile whose login is stale, "
                         "or map the tiers to another provider (config key tiers)",
    "usage_guard_missing": "install the projectops-extras plugin so pro-usage-guard sits next to pro-orchestra, "
                           "then run the command again",
    "usage_guard_failed": "run usage_cli.py status of pro-usage-guard by hand to see why it fails, then run the command again",
    "unknown_tier": "fix the kinds setting for that kind: its tier is low, mid or top",
    "unknown_runtime": "use one of the runtimes in details.runtimes",
    "runtime_unavailable": f"set up a runtime that fits (for a separate session: {' or '.join(runtimes.session_runtime_names())}), "
                           "or name another with --runtime",
    "runtime_mismatch": f"name a runtime that gives its own agent session ({', '.join(runtimes.session_runtime_names())}), "
                        "or drop --long / --needs-other-account",
    "no_open_worker": "leave a tab idle in this repo, or set workers.mode to auto or spawn (setup --answer workers.mode=auto)",
    "worker_mode_mismatch": "change workers.mode (setup --answer workers.mode=auto), or drop --long / --needs-other-account",
    "bad_text_file": "write the text to a non-empty UTF-8 file of at most 64 KB and pass its path",
    **runtimes.profile_refusal_next_steps(),
    "no_runtime_profile": "map that profile to an agent of the runtime (usage-guard agent_map), or name another runtime",
    "ack_not_sent": "do not acknowledge: act instead (verify, next order, report); a real message names its kind and carries the content; something to ask: --kind question, never refused for length",
    "bad_message_kind": "use one of the kinds in details.kinds",
    "bad_text": "pass the message text with --text-file <file> (or --text '<text>' in single quotes)",
    "send_to_self": "name another role in --to",
    "worker_to_worker": "a worker talks only to the lead: --to lead",
    "wrong_direction": "orders and answers go lead > worker, reports and questions go worker > lead, a handoff goes lead > successor",
    "task_required": "pass --task <id>; only a handoff may go without a task",
    "receiver_has_no_runtime": "record the receiver's runtime: orchestra_cli.py agent register --parent <lead> --id <id> "
                               "--kind <kind> --runtime <runtime>",
    "no_reply_expected": "do not reply to a report or an answer: act on it (verify, fail, next order); "
                         "a question for the user goes to orchestra_cli.py decide add",
    "repeated_message": "the receiver already has that text: add what is new and send again (a different text is never refused)",
    "bad_question": "pass the question with --question-file <file> (or --question '<text>' in single quotes)",
    "unknown_decision": "orchestra_cli.py decide list --all shows the decision ids",
    "decision_answered": "that decision already has an answer; open a new one with orchestra_cli.py decide add",
    "bad_decision_text": "pass the answer with --text-file <file> (or --text '<text>' in single quotes)",
    "not_successor": "no handover names this session as the next lead: a lead starts one with orchestra_cli.py lead check; "
                     "when the lead is gone, run lead take again with --force",
    "bad_observed": "pass one JSON object of agent id and alive, gone or unreachable, e.g. --observed '{\"agent-1\": \"gone\"}' "
                    "(orchestra_cli.py reap without flags lists the agents to ask)",
    "bad_task_id": "task ids are t1, t2, ...: fix the task id in ledger.json by hand",
    "lease_not_expired": "nothing to do: the worker renewed its lease or the task is not held any more; orchestra_cli.py status",
    "bad_orphan_policy": "set reap.orphans to adopt or stop (orchestra_cli.py effective shows where it is set)",
    "unknown_compare_run": "pass the id of another run of this project to --compare (the folders under work/orchestra/<project>/runs)",
    "compare_same_run": "pass another run id to --compare, or --run to change which run is shown",
    "open_tasks": "wait for those tasks to report (or mark them failed or interrupted), then close again; "
                  "--force closes anyway and leaves them as they are",
    "run_closed": "start a new run with orchestra_cli.py init; orchestra_cli.py metrics --run <run id> still shows this one",
    "current_not_cleared": "run orchestra_cli.py close again: the run is closed already, and it removes the pointer once the file is free",
    "run_already_closed": "orchestra_cli.py metrics --run <run id> still shows its figures; start a new run with orchestra_cli.py init",
    "bad_answer": "pass --answer <id>=<value> with a value the question accepts (orchestra_cli.py setup lists the questions and their options)",
    "unknown_answer": "use one of the ids in details.known (they are the config keys of the questions)",
    "no_version_yml": "run setup without --project to write only your own settings, or add a version.yml to the repo first",
    "bad_machine_name": "use letters, digits, - and _ (not here or all), e.g. mac, win, build-box",
    "bad_machine_value": "pass the id exactly as the runtime lists it",
    "machines_unreadable": "check that the app of that runtime is running here, then run the command again",
    "runtime_cannot_reach": "use one of the runtimes in details.runtimes",
    "no_pairing_link": "ask the user to copy the pairing link again on this computer (the whole https://... text), then run the command again",
    "no_clipboard": "the user runs this once in a terminal window on this computer, pastes the link there and presses Enter (never in the chat): "
                    "python3 ~/.projectops/bin/projectops_cli.py orchestra machine add <name> --os <os> --link-from stdin --yes; then go on "
                    "with machine add <name>",
    "own_pairing_link": "that link opens this computer: the line has to run on the OTHER machine; copy its link and run the command again",
    "machine_not_registered": "read details.problem; make a new pairing link on the other machine and try once more",
    "unknown_machine_ref": "run orchestra_cli.py machine add <name> --new to connect it again, or pass the --ref of a connected machine",
    "machine_already_saved": "use the name in details.name, or remove that entry first (orchestra_cli.py machine remove <name>)",
    "unknown_machine": "orchestra_cli.py machine list shows the names; orchestra_cli.py machine add <name> connects a new one",
    "machine_in_use": "wait for those tasks, or pass --force (their workers keep running there)",
    "machine_not_ready": "orchestra_cli.py machine add <name> finishes its setup",
    "machine_seat_unknown": "that computer did not say whether the model has room: wake it, update projectops there, then "
                            "dispatch again without --seat-file",
    "machine_offline": "ask the user to wake that computer and start the app there, or run the task on another machine",
    "no_machine_worker": "only a claimed task on another machine is stopped this way; orchestra_cli.py status",
    "needs_machine": "add --machine <name> or --on <names>, or leave those flags out",
    "no_git_remote": "another machine gets the code through git: add a remote named origin and push, or work on this computer",
    "unknown_commit": "pass an existing commit to --commit (git fetch first when another machine pushed it), or --repo when the work is in another repository",
    "commit_not_pushed": "another machine can only clone what is on the remote: with the user's permission push the branch, then run the command again",
    "bad_branch": "pass a valid git branch name",
    "protected_branch": "pass an issue branch: workers never push to the default branch",
    "branch_in_group": "a group only checks; give the change to one task with --machine <name> --branch <branch>",
    "bad_check": "pass --check '<name>=<command>' with a different short name each",
    "no_checks": "pass --check '<name>=<command>' at least once (take the commands from the repo's documents or CI, else ask the user once)",
    "bad_platforms": "platforms lists macos, windows or linux (version.yml > metadata.template.options.orchestra)",
    "unknown_group": "use one of the ids in details.groups",
    "bad_reply": "orchestra_cli.py status",
    "blocked_reply": "solve what blocked it (result.reply: checks, not_done), then orchestra_cli.py fail <task> and dispatch it again",
    "reply_required": "save the worker's final reply to a file and run orchestra_cli.py report <task> --reply-file <file>",
    "no_reply_task": "that worker reports itself (--summary-file); --reply-file is for workers on another machine or in a group",
    "bad_lock_name": "use letters (stored lowercase), digits and : . _ / - (at most 64), e.g. device:<serial> or release:my-repo",
    "device_leased": "another session holds this device through pro-launch (details tell who and until when): wait, or ask that session to "
                     "run launch_cli.py device release; never use the device meanwhile",
    "device_check_busy": "another process holds the device check for a long time: run the command again in a minute (nothing was changed)",
    "lock_needs_agent": "pass --agent-id (your id in this run)",
    "lock_not_yours": "only the holder or the lead of its run releases it; orchestra_cli.py lock list",
    "lock_leave_denied": "only the waiting agent or the lead of its run removes it from the line; a lead passes --run and --agent-id",
    "lock_left": "nothing to do; run orchestra_cli.py lock wait <name> again only if the lock is needed again",
    "resume_not_allowed": "run orchestra_cli.py lead resume as the current lead (--agent-id), or after details.resume_after "
                          "when the save point recorded one; orchestra_cli.py lead check ends the pause too when it continues",
}


@dataclass
class RunContext:
    """What every run command needs: language texts, project, the run folder"""
    texts: strings.Strings
    project_info: project.ProjectInfo
    run: Path
    run_id: str
    other_run: object = None  # a portfolio run that lists the same project (reading commands name it)

    @cached_property
    def effective(self) -> config.Effective:
        return accounts.apply(config.load(self.project_info), self.run)

    def retry_policy(self) -> ledger.RetryPolicy:
        return ledger.RetryPolicy(
            other_model_after_failures=self.effective.get("retry.other_model_after_failures"),
            stop_after_failures=self.effective.get("retry.stop_after_failures"))

    def lease_minutes(self, requested_minutes: Optional[float]) -> float:
        """--lease-minutes when given, else the lease_minutes setting"""
        return requested_minutes if requested_minutes is not None else self.effective.get("lease_minutes")


def run_option_parser() -> argparse.ArgumentParser:
    """Parent parser for the commands that act on a run: --run (default: the current run)"""
    run_option = argparse.ArgumentParser(add_help=False)
    run_option.add_argument("--run", help="run id (default: the current run)")
    run_option.add_argument("--term", type=int, help="the lead's term, the proof of a lead without an agent or session id")
    return run_option


def in_run(args, execute: Callable[[RunContext], dict]) -> dict:
    """Find the run (--run, else current) > run the command, or answer that there is no such run"""
    located = locate_run(args)
    if isinstance(located, dict):
        return located
    answer = _run_command(args, located, execute)
    _renew_handoff(located)
    return answer


def _run_command(args, located: RunContext, execute: Callable[[RunContext], dict]) -> dict:
    gate = getattr(args, "lead_only", None)
    if gate is None:
        return execute(located)
    with seat.locked(located.run):
        refused = seat.refusal(located.run, args.term) if gate(args, located.run) else None
        if refused:
            return refusal_answer(located, refused)
        seat.mark_seen(located.run, args.term)
        return execute(located)


def _renew_handoff(context: RunContext) -> None:
    """A take-over must not need the lead's last turn; a command that changed nothing costs a few file stats"""
    from . import handoff

    if store.closed_at_of(context.run) is not None:
        return
    try:
        handoff.renew_if_changed(context.run)
    except (store.StoreError, store.LockTimeoutError, OSError, ValueError):
        pass  # the command itself worked; the watcher and the next command try again


def locate_run(args) -> Union[RunContext, dict]:
    """The run a command means (run_lookup.find) as a RunContext, or the answer that there is none or more than one"""
    texts = strings.Strings(strings.language(args.lang))
    project_info = project.detect(Path.cwd())
    run_ref = getattr(args, "run", None)
    caller_ids = [value for value in (caller_identity.environment_session_id(),
                                      caller_identity.environment_runtime_agent_id()) if value]
    found = run_lookup.find(run_ref, project_info.key, caller_ids,
                            getattr(args, "command", None) in run_lookup.READING_COMMANDS)
    if found.candidates:
        return ambiguous_answer(texts, project_info.key, found.candidates)
    if found.record is None:
        if run_ref:
            return {"ok": False, "code": "unknown_run", "project": project_info.key, "run_id": run_ref,
                    "summary": texts.text("ledger.unknown_run", run_id=run_ref, project=project_info.key),
                    "next": "orchestra_cli.py find (lists every run)"}
        return {"ok": False, "code": "no_current_run", "project": project_info.key,
                "summary": texts.text("status.no_run", project=project_info.key),
                "next": 'orchestra_cli.py init --goal "<what this run should achieve>"'}
    record = found.record
    if record.project != project_info.key:
        project_info = _project_of(record, project_info)
    return RunContext(texts, project_info, record.path, record.run_id, found.other)


def ambiguous_answer(texts: strings.Strings, project_key: str, candidates) -> dict:
    """Refusal that lists the runs; the caller says which one with --run <name>"""
    rows = [{"name": record.name, "run_id": record.run_id, "project": record.project, "goal": record.goal,
             "is_portfolio": record.is_portfolio, "created_at": record.created_at} for record in candidates]
    listed = "; ".join(f"{record.label} ({record.project}: {record.goal or '-'})" for record in candidates)
    return {"ok": False, "code": "ambiguous_run", "project": project_key, "runs": rows,
            "summary": texts.text("lookup.ambiguous", runs=listed), "next": "run the command again with --run <name>"}


def _project_of(record, cwd_project: project.ProjectInfo) -> project.ProjectInfo:
    """The root and version.yml come from the root run.json records; without one, no version.yml is read"""
    recorded_root = store.root_of(record.path)
    if recorded_root is None:
        return project.ProjectInfo(key=record.project, root=cwd_project.root, version_yml=None)
    detected = project.detect(recorded_root)
    return project.ProjectInfo(key=record.project, root=detected.root, version_yml=detected.version_yml)


def refusal_answer(context: RunContext, refusal: Refusal) -> dict:
    """ok false with the refusal code, its details, a summary text and the next step"""
    # task_id stays null on a refusal that is not about one task
    answer = {"ok": False, "code": refusal.code, "project": context.project_info.key, "run_id": context.run_id,
              "task_id": refusal.details.get("task_id")}
    answer.update({"details": refusal.details,
                   "summary": context.texts.text(f"refusal.{refusal.code}", **text_params(refusal.details)),
                   "next": _next_step_of(refusal)})
    return answer


def _next_step_of(refusal: Refusal) -> Optional[str]:
    """The next step, with the lock name the refusal carries in place of <name>"""
    step = REFUSAL_NEXT_STEPS.get(refusal.code)
    name = refusal.details.get("name")
    return step.replace("<name>", str(name)) if step and name else step


def text_params(values: dict) -> dict:
    """Values for a summary template: lists joined, missing values shown as ?"""
    params = {}
    for key, value in values.items():
        if isinstance(value, (list, tuple)):
            value = ", ".join(str(entry) for entry in value)
        params[key] = "?" if value is None else value
    # A task record calls its id "id"; the summary texts say task_id
    if "id" in values:
        params["task_id"] = values["id"]
    return params
