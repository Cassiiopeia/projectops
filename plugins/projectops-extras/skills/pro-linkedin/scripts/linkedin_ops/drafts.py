"""A change the user is asked to approve: validated values, a frozen copy of the image and a confirmation code"""
from __future__ import annotations

import hashlib
import json
import secrets
import shutil
import time
from pathlib import Path

from linkedin_ops import recipes, store

KEEP_DAYS = 30
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".gif")
IMAGE_MAXIMUM_BYTES = 8 * 1024 * 1024
ID_PATTERN_LENGTH = 8


class DraftError(ValueError):
    pass


def _folder() -> Path:
    folder = store.work_folder() / "drafts"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def confirm_code(draft: dict) -> str:
    """Changes whenever the action, a value, the target page or the image changes"""
    content = {key: draft[key] for key in ("id", "action", "values", "url", "image_hash")}
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:ID_PATTERN_LENGTH]


def _check_value(name: str, spec: dict, value):
    kind = spec.get("type", "text")
    if isinstance(value, int) and kind in ("month", "year"):
        value = str(value)
    if not isinstance(value, str) or not value.strip():
        raise DraftError(f"{name} must be non-empty text")
    value = value.replace("\r\n", "\n").strip()
    if kind == "month" and not (value.isdigit() and 1 <= int(value) <= 12):
        raise DraftError(f"{name} must be 1-12")
    if kind == "year" and not (value.isdigit() and 1900 <= int(value) <= 2100):
        raise DraftError(f"{name} must be a four-digit year")
    if kind == "text" and not spec.get("is_multiline") and "\n" in value:
        raise DraftError(f"{name} must be one line")
    if spec.get("max") and len(value) > spec["max"]:
        raise DraftError(f"{name} is {len(value)} characters; the limit is {spec['max']}")
    return str(int(value)) if kind == "month" else value


def build(action: str, raw: dict) -> dict:
    recipe = recipes.load(action)
    params = recipe["params"]
    unknown = sorted(set(raw) - set(params))
    if unknown:
        raise DraftError(f"unknown field(s) {', '.join(unknown)}; fields: {', '.join(params)}")
    missing = [name for name, spec in params.items() if spec.get("is_required") and name not in raw]
    if missing:
        raise DraftError(f"missing field(s): {', '.join(missing)}")
    if recipe.get("needs_one_of") and not set(recipe["needs_one_of"]) & set(raw):
        raise DraftError(f"give at least one of: {', '.join(recipe['needs_one_of'])}")
    draft = {"id": secrets.token_hex(4), "action": action, "values": {}, "image_hash": None, "image": None,
             "status": "prepared", "created": time.time()}
    url = recipe["url"]
    image_source = None
    for name, value in raw.items():
        spec = params[name]
        kind = spec.get("type", "text")
        if kind == "file":
            image_source = Path(str(value)).expanduser()
            if not image_source.is_file() or image_source.suffix.lower() not in IMAGE_SUFFIXES:
                raise DraftError(f"{name} must be an existing jpg, png or gif file")
            if image_source.stat().st_size > IMAGE_MAXIMUM_BYTES:
                raise DraftError(f"{name} is larger than 8 MB")
        elif kind == "post_url":
            url = recipes.post_path(str(value))
        elif kind == "form_id":
            if not str(value).isdigit():
                raise DraftError(f"{name} must be the number from the edit address (see `read`)")
            url = url.replace("{id}", str(value))
        else:
            draft["values"][name] = _check_value(name, spec, value)
    draft["url"] = url
    if image_source:
        copy = _folder() / f"{draft['id']}{image_source.suffix.lower()}"
        shutil.copyfile(image_source, copy)
        draft["image"], draft["image_hash"] = str(copy), _file_hash(copy)
        draft["image_name"] = image_source.name
    save(draft)
    return draft


def preview(draft: dict) -> str:
    """Exactly what will be entered — the agent shows this to the user as is"""
    lines = [f"Action: {draft['action']}", f"Page: {recipes.base_url()}{draft['url']}"]
    for name, value in draft["values"].items():
        lines.append(f"{name}:\n{value}" if "\n" in value else f"{name}: {value}")
    if draft.get("image"):
        size = Path(draft["image"]).stat().st_size
        lines.append(f"image: {draft['image_name']} ({size // 1024} KB)")
    return "\n".join(lines)


def save(draft: dict) -> None:
    store.write_json(_folder() / f"{draft['id']}.json", draft)


def load(draft_id: str) -> dict:
    if not draft_id.isalnum():
        raise DraftError("draft id is letters and digits")
    draft = store.read_json(_folder() / f"{draft_id}.json", None)
    if draft is None:
        raise DraftError(f"no draft {draft_id!r}; list them with `drafts`")
    if draft.get("image") and (not Path(draft["image"]).is_file() or _file_hash(Path(draft["image"])) != draft["image_hash"]):
        raise DraftError("the stored image changed; run prepare again")
    return draft


def discard(draft_id: str) -> None:
    draft = load(draft_id)
    if draft.get("image"):
        Path(draft["image"]).unlink(missing_ok=True)
    (_folder() / f"{draft_id}.json").unlink(missing_ok=True)


def prune(now: float | None = None) -> None:
    now = time.time() if now is None else now
    for path in _folder().iterdir():
        if now - path.stat().st_mtime > KEEP_DAYS * 86400:
            path.unlink(missing_ok=True)


def summaries() -> list[dict]:
    rows = [store.read_json(path, {}) for path in sorted(_folder().glob("*.json"))]
    return [{"id": d["id"], "action": d["action"], "status": d["status"],
             "created": time.strftime("%Y-%m-%d %H:%M", time.localtime(d["created"]))} for d in rows if d]
