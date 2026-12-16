"""restore of orchestra_cli: a damaged state file of a run and the copy kept beside it
It only reports, with what the copy lacks, until --yes; nothing is restored by itself and the damaged file is kept
"""
from __future__ import annotations

import argparse
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from . import project, run_lookup, seat, store
from .run_context import RunContext, in_run, refusal_answer, run_option_parser

# Ids a record carries: compared as text, the damaged file cannot be parsed
RECORD_ID_PATTERN = re.compile(r'"(?:id|agent_id|task_id)"\s*:\s*"([^"]+)"')
MAX_MISSING_IDS = 20


def cmd_restore(args) -> dict:
    """Damaged files of the run > what each copy holds and lacks > with --yes (the lead, when it can be told) restore"""
    def execute(context: RunContext) -> dict:
        with seat.locked(context.run):
            files = _damaged_files(context.run)
            if args.is_confirmed and files:
                # A damaged roster cannot say who leads: the user's word is what counts then
                refused = None if _is_damaged(context.run / store.ROSTER_FILE_NAME) else seat.refusal(context.run, args.term)
                if refused:
                    return refusal_answer(context, refused)
                for report in files:
                    if report["copy"]:
                        report["kept_as"] = _restore(context.run / report["file"])
        return _answer(context, files, args.is_confirmed)

    # A run with a damaged run.json is left out of the open runs: it is the one restore is for
    if args.run is None:
        damaged = [record for record in run_lookup.runs_of(project.detect(Path.cwd()).key)
                   if record.state == run_lookup.STATE_DAMAGED]
        if len(damaged) == 1:
            args.run = damaged[0].run_id
    return in_run(args, execute)


def _answer(context: RunContext, files: list, is_confirmed: bool) -> dict:
    if not files:
        code = "nothing_damaged"
    elif not any(report["copy"] for report in files):
        code = "no_copy"
    else:
        code = "restored" if is_confirmed else "restore_report"
    names = ", ".join(report["file"] for report in files)
    return {"ok": code != "no_copy", "code": code, "run_id": context.run_id, "files": files,
            "summary": context.texts.text(f"restore.{code}", files=names),
            "next": "show the user what each copy lacks; on their word: restore --yes" if code == "restore_report"
                    else "fix that file by hand, or start a new run" if code == "no_copy" else None}


def _damaged_files(run: Path) -> list:
    reports = []
    for name in store.MIRRORED_FILE_NAMES:
        path = run / name
        if not _is_damaged(path):
            continue
        copy_path = store.copy_path_of(path)
        has_copy = copy_path.is_file() and not _is_damaged(copy_path)
        damaged_text = path.read_text(encoding="utf-8", errors="replace")
        missing = sorted(set(RECORD_ID_PATTERN.findall(damaged_text))
                         - set(RECORD_ID_PATTERN.findall(copy_path.read_text(encoding="utf-8")))) if has_copy else []
        reports.append({"file": name, "damaged_at": _time_of(path),
                        "copy": {"saved_at": _time_of(copy_path), "records": _record_counts(copy_path),
                                 "missing_ids": missing[:MAX_MISSING_IDS]} if has_copy else None})
    return reports


def _is_damaged(path: Path) -> bool:
    try:
        store.read_json(path, {})
    except store.StoreError:
        return True
    return False


def _record_counts(path: Path) -> dict:
    """{key: number of records} for every list or object in the file, e.g. tasks, agents, entries"""
    return {key: len(value) for key, value in store.read_json(path, {}).items() if isinstance(value, (list, dict))}


def _time_of(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")


def _restore(path: Path) -> Optional[str]:
    """Damaged file set aside under a dated name > the copy written in its place with the same permissions"""
    with store.locked(path):
        mode = path.stat().st_mode & 0o777
        data = store.read_json(store.copy_path_of(path), {})
        kept = path.with_name(f"{path.name}.damaged-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}")
        path.replace(kept)
        store.write_json(path, data, mode)
    return kept.name


def register(commands_parser: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    restore = commands_parser.add_parser("restore", parents=[common, run_option_parser()],
                                         help="report a damaged state file and, with --yes, restore its copy (lead)")
    restore.add_argument("--yes", dest="is_confirmed", action="store_true", help="restore after the user agreed")
    restore.set_defaults(handler=cmd_restore)
