"""Z.ai coding plan (plan name only: the API reports no usage percent)
Ported to Python with changes from Paseo (Apache-2.0) plugins/zai-usage-source/server/usage.ts.
"""
from __future__ import annotations

import os
from pathlib import Path

from .. import snapshot as shape
from . import base

ID = "zai"
LABEL = "Z.ai (GLM)"
USAGE_URL = "https://api.z.ai/api/biz/subscription/list"
TOKEN_ENV_NAMES = ("Z_AI_API_KEY", "ZAI_API_KEY", "GLM_API_KEY")


def _credentials_file() -> Path:
    config_home = Path(os.environ["XDG_CONFIG_HOME"]) if os.environ.get("XDG_CONFIG_HOME") else base.home() / ".config"
    return config_home / "glm-acp-agent" / "credentials.json"


def discover() -> list[shape.ProfileRef]:
    env_profiles = base.env_token_profiles(ID, TOKEN_ENV_NAMES)
    if env_profiles:
        return env_profiles
    path = _credentials_file()
    return [profile_for_path(path)] if _token_from_file(path) else []


def profile_for_path(path, source: str = "auto", note: str | None = None) -> shape.ProfileRef:
    return base.single_profile(ID, path, Path(path).expanduser().parent.name, source=source, note=note)


def _token_from_file(path) -> str | None:
    token = base.as_dict(base.read_json_file(path)).get("z_ai_api_key")
    return token if isinstance(token, str) and token else None


def locate_credential(ref: shape.ProfileRef) -> shape.CredentialRef:
    if base.is_env_profile(ref, TOKEN_ENV_NAMES):
        return shape.CredentialRef("env", ref.note)
    return shape.CredentialRef("file", ref.path) if ref.path and _token_from_file(ref.path) else shape.CredentialRef("none")


def fetch(ref: shape.ProfileRef, alias: str) -> shape.UsageSnapshot:
    token = base.env_value(ref.note) if base.is_env_profile(ref, TOKEN_ENV_NAMES) else (_token_from_file(ref.path) if ref.path else None)
    if not token:
        return shape.failed(ref, alias, shape.STATUS_NO_CREDENTIAL, "sign_in", tool=LABEL, command="glm-acp-agent")
    answer = base.http_request(USAGE_URL, {"Authorization": f"Bearer {token}", "Accept": "application/json"})
    if answer.status != 200:
        return base.classify_http_failure(ref, alias, answer, LABEL, "glm-acp-agent")
    data = answer.json()
    plans = base.as_list(base.as_dict(data).get("data"))
    subscription = base.as_dict(plans[0]) if plans else {}
    if not subscription:
        return shape.failed(ref, alias, shape.STATUS_UNSUPPORTED, "no_quota", detail="no active coding plan")
    extra = {key: subscription.get(key) for key in ("status", "valid", "purchaseTime") if subscription.get(key)}
    return shape.UsageSnapshot(ID, alias, ref.path, plan=str(subscription.get("productName") or "") or None,
                               extra_usage=extra or None)
