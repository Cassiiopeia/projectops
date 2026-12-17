"""pro-pm subcommands: status, waiting, gaps, digest (read-only over GitHub) and memory (the owner's learned rules)."""
from __future__ import annotations

import datetime as dt

from common.config import get_github_pat
from common.emit import emit
from common.gh_client import GitHubAPIError
from common.memory import stats
from common.preferences import detect_repo
from pro_pm import memory_store
from pro_pm.collect import collect_repo
from pro_pm.ledger import render_ledger
from pro_pm.report import build_digest, build_status, evidence_rows, waiting_for_person

# Recurring gap kinds the tool records by itself (same repo seen on different days)
NO_EVIDENCE_KEY = "gap:no-evidence"
LABEL_KEY_PREFIX = "gap:label:"


def _split_repos(text: str | None) -> list[tuple[str, str]]:
    """owner/repo or a GitHub URL, comma-separated; without --repos the origin remote of the working folder"""
    if not text:
        owner, repo = detect_repo()
        return [(owner, repo)] if owner and repo else []
    pairs = []
    for part in text.split(","):
        part = part.strip().removesuffix(".git").rstrip("/")
        owner, _, repo = part.rpartition("github.com/")[2].partition("/")
        if owner and repo and "/" not in repo:
            pairs.append((owner, repo))
    return pairs


def _today() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


def _collect_all(args) -> tuple[list[dict], list[dict]]:
    """--repos > snapshots; a repo that fails is reported in errors and the others continue"""
    snapshots, errors = [], []
    for owner, repo in _split_repos(args.repos):
        pat = get_github_pat(owner, repo)
        if not pat:
            errors.append({"repo": f"{owner}/{repo}", "code": "missing_pat"})
            continue
        try:
            snapshots.append(collect_repo(owner, repo, pat, args.since or _today(), args.comment_calls))
        except GitHubAPIError as error:
            errors.append({"repo": f"{owner}/{repo}", "code": f"github_api_{error.status_code}", "error": str(error)})
    return snapshots, errors


def _attach_memory(payload: dict, snapshots: list[dict]) -> dict:
    """Applied memory items for these repos ride inside the answer (nobody has to remember to ask)"""
    exposed = memory_store.exposed_for([s["repo"] for s in snapshots])
    if exposed:
        payload["memory"] = exposed
    return payload


def _need_repos(args) -> bool:
    return bool(_split_repos(args.repos))


def _bad_repos() -> int:
    return emit({"ok": False, "code": "bad_args", "error": "--repos needs owner/repo[,owner/repo...] (or run inside a repo whose origin is on GitHub)",
                 "usage": "status --repos owner/repo[,owner/repo] [--since YYYY-MM-DD]"})


def cmd_status(args) -> int:
    if not _need_repos(args):
        return _bad_repos()
    snapshots, errors = _collect_all(args)
    repos = [build_status(s) for s in snapshots]
    waiting_total = sum(len(r["waiting"]) for r in repos)
    gap_total = sum(len(r["missing_evidence"]) + len(r["label_anomalies"]) for r in repos)
    payload = {"code": "status", "since": args.since or _today(), "repos": repos, "errors": errors,
               "summary": f"{len(repos)} repos: {waiting_total} waiting for a person, {gap_total} gap(s) in evidence or labels",
               "next": "word each waiting item as one question with a recommendation; fix gaps with pro-github finish-issue or add-comment"}
    return emit(_attach_memory(payload, snapshots))


def cmd_waiting(args) -> int:
    if not _need_repos(args):
        return _bad_repos()
    snapshots, errors = _collect_all(args)
    items = [{"repo": s["repo"], **w} for s in snapshots for w in waiting_for_person(s)]
    payload = {"code": "waiting", "waiting": items, "errors": errors, "summary": f"{len(items)} issues wait for a person",
               "next": "ask the person each decision (one question, a recommendation); a decision line is `Decision needed: <question>` in an issue comment"}
    return emit(_attach_memory(payload, snapshots))


def _record_recurring_gaps(statuses: list[dict]) -> list[dict]:
    """The tool saw a gap itself: count it once for today. Returns items that just became applied (for learn_hint)"""
    became_applied = []
    for status in statuses:
        observed = []
        if status["missing_evidence"]:
            observed.append((NO_EVIDENCE_KEY, "closed done issues are left without result evidence"))
        for kind in sorted({a["anomaly"] for a in status["label_anomalies"]}):
            observed.append((LABEL_KEY_PREFIX + kind, f"status label problem recurs: {kind}"))
        for key, text in observed:
            item = memory_store.record_observation("gap", status["repo"], key, text)
            if stats(item)[0] == memory_store.APPLY_AFTER_SEEN and not item.get("confirmed"):
                became_applied.append(item)
    return became_applied


def cmd_gaps(args) -> int:
    if not _need_repos(args):
        return _bad_repos()
    snapshots, errors = _collect_all(args)
    statuses = [build_status(s) for s in snapshots]
    payload = {"code": "gaps", "since": args.since or _today(), "errors": errors,
               "repos": [{"repo": st["repo"], "has_status_scheme": st["has_status_scheme"], "missing_evidence": st["missing_evidence"],
                          "evidence_unknown": st["evidence_unknown"], "label_anomalies": st["label_anomalies"]} for st in statuses]}
    if args.ledger:
        payload["ledger"] = render_ledger(statuses, {s["repo"]: evidence_rows(s) for s in snapshots})
    recurring = _record_recurring_gaps(statuses)
    if recurring:
        payload["learn_hint"] = ("recurring gaps: " + ", ".join(f"{i['area']} {i['key']}" for i in recurring)
                                 + ". If the person gives a rule for it, record it with `memory add`; otherwise do not.")
    gap_total = sum(len(r["missing_evidence"]) + len(r["label_anomalies"]) for r in payload["repos"])
    payload["summary"] = f"{gap_total} gaps over {len(statuses)} repos"
    payload["next"] = "add the missing evidence with pro-github add-comment (only evidence you verified), fix labels with finish-issue"
    return emit(_attach_memory(payload, snapshots))


def cmd_digest(args) -> int:
    if not _need_repos(args):
        return _bad_repos()
    snapshots, errors = _collect_all(args)
    repos = [build_digest(s) for s in snapshots]
    payload = {"code": "digest", "since": args.since or _today(), "repos": repos, "errors": errors,
               "summary": f"{sum(len(r['closed_done']) for r in repos)} closed done, {sum(len(r['merged_prs']) for r in repos)} PRs merged",
               "next": "write the day's digest from these numbers; name what is not checked"}
    return emit(_attach_memory(payload, snapshots))


def cmd_memory(args) -> int:
    try:
        if args.action == "list":
            items = memory_store.list_for(args.repo.split(",") if args.repo else None)
            return emit({"code": "memory_list", "items": items, "summary": f"{len(items)} memory items",
                         "next": "confirm, correct or delete items with `memory confirm|correct|delete --id N`"})
        if args.action == "add":
            if not (args.kind and args.repo and args.text):
                return emit({"ok": False, "code": "bad_args", "error": "add needs --kind, --repo and --text",
                             "usage": "memory add --kind priority|evidence|autonomy|correction --repo owner/repo|* --text RULE [--confirmed]"})
            result = memory_store.add_item(args.kind, args.repo, args.text, is_confirmed=args.confirmed)
            return emit({"code": "memory_added", **result, "summary": "memory item saved",
                         "next": "a rule is applied only after it is confirmed or seen twice"})
        if args.id is None:
            return emit({"ok": False, "code": "bad_args", "error": f"{args.action} needs --id",
                         "usage": f"memory {args.action} --id N"})
        item = memory_store.change_item(args.id, args.action, args.text)
        return emit({"code": f"memory_{args.action}", "item": item, "summary": f"memory item {args.id}: {args.action}",
                     "next": "memory list"})
    except memory_store.MemoryError as error:
        return emit({"ok": False, "code": "memory_refused", "error": str(error), "next": "memory list"})
