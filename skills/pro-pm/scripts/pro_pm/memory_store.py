"""What pro-pm learns per owner and repo: priorities, accepted evidence, autonomy, corrections, recurring gaps (this computer only, memory-principles.md)"""
from __future__ import annotations

import json
from pathlib import Path

from common import memory
from common.projectops_paths import work_dir
from common.redact import redact_text

SKILL_FOLDER = "pro-pm"
MEMORY_FILE_NAME = "memory.json"
SEEN_FILE_NAME = "memory-seen.json"
KINDS = ("priority", "evidence", "autonomy", "correction", "gap")
# Applies to every repo of the owner
ALL_REPOS = "*"
# Items shown per answer and characters per item (memory-principles §1)
EXPOSED_ITEM_LIMIT = 3
EXPOSED_TEXT_LIMIT = 200
# A preference is applied only after the person confirmed it or the tool saw it this many times
APPLY_AFTER_SEEN = 2


class MemoryError(ValueError):
    """A write was refused; the message says why"""


def _file(name: str) -> Path:
    return work_dir(SKILL_FOLDER) / name


def load_items() -> list[dict]:
    try:
        data = json.loads(_file(MEMORY_FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = data.get("items") if isinstance(data, dict) else None
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def save_items(items: list[dict]) -> None:
    path = _file(MEMORY_FILE_NAME)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(path)


def is_applied(item: dict) -> bool:
    """Confirmed by the person, or seen at least twice by the tool"""
    ok, _, _ = memory.stats(item)
    return bool(item.get("confirmed")) or ok >= APPLY_AFTER_SEEN


def check_text(text: str) -> str:
    """Text > the text to store, or a refusal: one line, no secret or personal value, short"""
    clean = " ".join(str(text or "").split())
    if not clean:
        raise MemoryError("text is empty")
    if "\n" in str(text).strip():
        raise MemoryError("one line only: memory holds the rule, not the conversation")
    if redact_text(clean)[0] != clean:
        raise MemoryError("the text looks like it holds a secret or personal value; write the rule without it")
    if len(clean) > 2 * EXPOSED_TEXT_LIMIT:
        raise MemoryError(f"too long ({len(clean)} characters); write the rule in {EXPOSED_TEXT_LIMIT} characters")
    return clean


def _next_id(items: list[dict]) -> int:
    return max((int(item.get("id", 0)) for item in items), default=0) + 1


def record_observation(kind: str, repo: str, key: str, text: str, now: str | None = None) -> dict:
    """The tool saw something itself (a recurring gap): add it or count it once more for the day"""
    items = load_items()
    probe = {"area": repo, "key": key, "how": text}
    index, _ = memory.find_similar(probe, items)
    if index is None:
        item = {"id": _next_id(items), "kind": kind, "area": repo, "key": key, "how": memory.clip(text, EXPOSED_TEXT_LIMIT),
                "source": "tool", "confirmed": False, "added": memory.today(now)}
        items.append(item)
    else:
        item = items[index]
    memory.bump(item, "ok", now)
    save_items(items)
    return item


def add_item(kind: str, repo: str, text: str, is_confirmed: bool = False, now: str | None = None) -> dict:
    """The agent writes a lesson (after the tool hinted at it). Similar items merge; ambiguous ones come back as related."""
    if kind not in KINDS or kind == "gap":
        raise MemoryError(f"kind must be one of {', '.join(k for k in KINDS if k != 'gap')}")
    clean = check_text(text)
    items = load_items()
    probe = {"area": repo, "how": clean}
    index, related = memory.find_similar(probe, items)
    if index is None:
        item = {"id": _next_id(items), "kind": kind, "area": repo, "how": clean, "source": "agent",
                "confirmed": is_confirmed, "added": memory.today(now)}
        items.append(item)
    else:
        item = items[index]
        item["confirmed"] = bool(item.get("confirmed")) or is_confirmed
    memory.bump(item, "ok", now)
    save_items(items)
    return {"item": item, "merged_into": item["id"] if index is not None else None,
            "related": [{"id": items[i]["id"], "score": score} for i, score in related]}


def find_by_id(items: list[dict], item_id: int) -> dict:
    for item in items:
        if item.get("id") == item_id:
            return item
    raise MemoryError(f"no memory item with id {item_id}")


def change_item(item_id: int, action: str, text: str | None = None) -> dict | None:
    """confirm | correct | delete by id: the person can always fix or remove what was learned"""
    items = load_items()
    item = find_by_id(items, item_id)
    if action == "delete":
        items.remove(item)
        save_items(items)
        return None
    if action == "confirm":
        item["confirmed"] = True
        item.pop("verify", None)
    elif action == "correct":
        item["how"] = check_text(text or "")
        item["confirmed"] = True
        item.pop("verify", None)
    save_items(items)
    return item


def list_for(repos: list[str] | None) -> list[dict]:
    """Every item, or the items of the given repos and the all-repos ones, best first"""
    items = load_items()
    if repos is not None:
        items = [i for i in items if i.get("area") in (*repos, ALL_REPOS)]
    return sorted(items, key=memory.rank, reverse=True)


def exposed_for(repos: list[str], now: str | None = None) -> list[dict]:
    """Applied items for these repos that ride inside an answer: once per day per repo, 3 items, 200 characters each"""
    seen_file = _file(SEEN_FILE_NAME)
    chosen: list[dict] = []
    for area in (*repos, ALL_REPOS):
        if memory.seen_today(seen_file, area, now):
            continue
        candidates = [i for i in list_for([area]) if i.get("area") == area and is_applied(i) and not memory.hidden(i)]
        chosen.extend(candidates)
    chosen.sort(key=memory.rank, reverse=True)
    return [{"id": i["id"], "kind": i["kind"], "repo": i["area"], "rule": memory.clip(i["how"], EXPOSED_TEXT_LIMIT),
             "verify": memory.needs_verify(i, now)} for i in chosen[:EXPOSED_ITEM_LIMIT]]
