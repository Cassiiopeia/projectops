"""Actions secrets: list, create or update after PyNaCl encryption."""

from __future__ import annotations

import base64
import subprocess
import sys
import urllib.parse

from common import gh_client as client
from common.github_rest.transport import _API_BASE, PyNaClMissingError


def list_secrets(owner: str, repo: str, pat: str) -> list[dict]:
    """Return the list of Actions secrets."""
    data = client._request("GET", f"{_API_BASE}/repos/{owner}/{repo}/actions/secrets?per_page=100", None, pat)
    return [
        {"name": item["name"], "updated_at": item.get("updated_at")}
        for item in data.get("secrets", [])
    ]


# Page size of the Actions secret and variable list endpoints (GitHub maximum)
_NAMES_PAGE_SIZE = 100


def _list_names(path: str, collection_key: str, pat: str) -> list[str]:
    """Paged list endpoint > item names only (values are never requested)"""
    names: list[str] = []
    page = 1
    while True:
        data = client._request("GET", f"{_API_BASE}{path}?per_page={_NAMES_PAGE_SIZE}&page={page}", None, pat)
        items = data.get(collection_key, []) if isinstance(data, dict) else []
        names.extend(item["name"] for item in items if isinstance(item, dict) and item.get("name"))
        if len(items) < _NAMES_PAGE_SIZE:
            return names
        page += 1


def list_secret_names(owner: str, repo: str, pat: str) -> list[str]:
    """Repository Actions secret names (every page)"""
    return _list_names(f"/repos/{owner}/{repo}/actions/secrets", "secrets", pat)


def list_organization_secret_names(owner: str, repo: str, pat: str) -> list[str]:
    """Organization secret names shared with this repository (GitHubAPIError for personal repos or missing access)"""
    return _list_names(f"/repos/{owner}/{repo}/actions/organization-secrets", "secrets", pat)


def list_variable_names(owner: str, repo: str, pat: str) -> list[str]:
    """Repository Actions variable names (workflows may fall back to vars.NAME)"""
    return _list_names(f"/repos/{owner}/{repo}/actions/variables", "variables", pat)


def list_variables(owner: str, repo: str, pat: str) -> list[dict]:
    """Repository Actions variables with their values (variables are readable, unlike secrets)"""
    items: list[dict] = []
    page = 1
    while True:
        url = f"{_API_BASE}/repos/{owner}/{repo}/actions/variables?per_page=30&page={page}"
        found = client._request("GET", url, None, pat).get("variables", [])
        items.extend(found)
        if len(found) < 30:
            return items
        page += 1


def _load_nacl_public():
    """Load PyNaCl. If missing, try installing it once."""
    try:
        from nacl import encoding, public
        return encoding, public
    except ImportError:
        try:
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "PyNaCl", "-q"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            from nacl import encoding, public
            return encoding, public
        except Exception as e:
            raise PyNaClMissingError("PyNaCl is not available. Install it manually: pip install PyNaCl") from e


def _encrypt_secret(public_key: str, value: str) -> str:
    encoding, public = client._load_nacl_public()
    public_key_obj = public.PublicKey(public_key.encode("utf-8"), encoding.Base64Encoder())
    sealed_box = public.SealedBox(public_key_obj)
    encrypted = sealed_box.encrypt(value.encode("utf-8"))
    return base64.b64encode(encrypted).decode("utf-8")


def set_secret(owner: str, repo: str, name: str, value: str, pat: str) -> dict:
    """Encrypt an Actions secret and create or update it."""
    key = client._request("GET", f"{_API_BASE}/repos/{owner}/{repo}/actions/secrets/public-key", None, pat)
    encrypted_value = client._encrypt_secret(key["key"], value)
    client._request(
        "PUT",
        f"{_API_BASE}/repos/{owner}/{repo}/actions/secrets/{urllib.parse.quote(name, safe='')}",
        {"encrypted_value": encrypted_value, "key_id": key["key_id"]},
        pat,
    )
    return {"name": name, "status": "updated"}
