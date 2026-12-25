"""config.json for an agent: read with secrets hidden, write one key that holds no secret"""
from __future__ import annotations

import re
from typing import Any, Optional

from common import config
from common.preferences import _find_repo

HIDDEN = "<set>"
# Key names that hold a secret (camelCase is split first); "_cred" keys are store entry names, not secrets
_SECRET_KEY_RE = re.compile(
    r"(^|_)(pat|tokens?|password|passwd|pwd|secrets?|api_?keys?|access_?keys?(_?id)?|private_?keys?|passphrase"
    r"|session_?id|authorization|cookie)$")
# Token shapes and URL user:password, wherever they are stored
_SECRET_VALUE_RE = re.compile(
    r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}"
    r"|xox[abprs]-[\w-]{10,}|figd_[\w-]{20,}|AIza[0-9A-Za-z_-]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|hooks\.slack\.com/services/|discord(?:app)?\.com/api/webhooks/|eyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]{5,}"
    r"|://[^/\s:@]+:[^/\s@]+@")
# Fields of a credential store entry that describe it; every other field of an entry is hidden
_CREDENTIAL_PUBLIC_FIELDS = ("kind", "provider", "use_when", "scope", "notes", "user", "username", "host", "port")


def _is_secret_key(name: str, path: tuple = ()) -> bool:
    # project-blueprint registry: `secrets` lists secret names and file paths, which the skill reads
    if name == "secrets" and path[:2] == ("project-blueprint", "projects") and path[-1:] == ("[]",):
        return False
    snake = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(name)).lower().replace("-", "_")
    return bool(_SECRET_KEY_RE.search(snake))


def _hide(value: Any, name: str) -> Any:
    # "max_tokens": 4000 is a count, not a token
    is_count = str(name).lower().endswith("tokens") and isinstance(value, (int, float))
    return value if value in (None, "") or isinstance(value, bool) or is_count else HIDDEN


def masked(node: Any, path: tuple = ()) -> Any:
    """Copy of node with every secret replaced by HIDDEN"""
    if isinstance(node, dict):
        # launch.credentials.<name>: a store entry
        is_entry = len(path) == 3 and path[:2] == ("launch", "credentials")
        return {key: _hide(value, key) if _is_secret_key(key, path) or (is_entry and key not in _CREDENTIAL_PUBLIC_FIELDS)
                else masked(value, (*path, key)) for key, value in node.items()}
    if isinstance(node, list):
        return [masked(item, (*path, "[]")) for item in node]
    if isinstance(node, str) and _SECRET_VALUE_RE.search(node):
        return HIDDEN
    return node


def _holds_secret(node: Any, path: tuple) -> bool:
    return masked(node, path) != node


def _loaded() -> dict:
    data, status = config.load_with_status()
    if status == "unreadable" or (data is not None and not isinstance(data, dict)):
        raise ValueError("config.json is not readable JSON; fix it first, nothing was changed")
    return data or {}


def view(section: Optional[str], owner: Optional[str], repo: Optional[str]) -> dict:
    """{"config": masked file or section, "this_repo": masked github.repos[] entry or None}"""
    data = _loaded()
    hidden = masked(data)
    entry = _find_repo(data, owner, repo)
    return {"config": hidden.get(section) if section else hidden,
            "this_repo": masked(entry, ("github", "repos", "[]")) if entry else None}


def put(path: str, value: Any, owner: Optional[str], repo: Optional[str], *, is_removal: bool = False) -> Any:
    """Set or remove one dotted key (inside the repo entry when owner is given). Returns the masked value.
    Raises ValueError without touching the file: secret key or value, or a node that holds a secret"""
    parts = tuple(part for part in path.split(".") if part)
    if not parts:
        raise ValueError("empty key path")
    full_path = ("github", "repos", "[]", *parts) if owner else parts
    if any(_is_secret_key(part, full_path[:len(full_path) - len(parts) + index]) for index, part in enumerate(parts)) or full_path[:2] == ("launch", "credentials"):
        raise ValueError("secrets are not written this way: the user types it into "
                         "`launch cred set --name <name> --secret-field token --prompt`, then put the name in a *_cred key")
    if not is_removal and _holds_secret({parts[-1]: value}, full_path[:-1]):
        raise ValueError("the value looks like a secret; it was not written")

    data = _loaded()
    node = data
    if owner:
        node = _find_repo(data, owner, repo)
        if node is None:
            if is_removal:
                return None
            node = {"owner": owner, "repo": repo}
            data.setdefault("github", {}).setdefault("repos", []).append(node)

    # Walk to the parent of the key (missing objects are created, other types are not replaced)
    for index, part in enumerate(parts[:-1]):
        if part not in node:
            if is_removal:
                return None
            node[part] = {}
        node = node[part]
        if not isinstance(node, dict):
            raise ValueError(f"{'.'.join(parts[:index + 1])} is not an object")

    leaf = parts[-1]
    if leaf in node and _holds_secret({leaf: node[leaf]}, full_path[:-1]):
        raise ValueError(f"{path} holds a secret; change one key inside it instead")
    if is_removal:
        node.pop(leaf, None)
    else:
        node[leaf] = value
    config.save(data)
    return None if is_removal else masked({leaf: value}, full_path[:-1])[leaf]
