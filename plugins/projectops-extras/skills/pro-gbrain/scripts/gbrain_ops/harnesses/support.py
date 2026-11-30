"""Does GBrain wire a harness itself? `gbrain setup <name> --dry-run` answers; official support always wins"""
from __future__ import annotations

from .. import runtime

# GBrain's refusal for a harness it does not wire yet
UNSUPPORTED_CODE = "setup_harness_unsupported"


def official_support(adapter, args) -> dict:
    """{supported, name, code}: name = the GBrain harness name that accepted; code gbrain_missing stops any bridge"""
    for name in adapter.official_names():
        preview = runtime.run(["setup", name, "--dry-run", "--json"], args)
        if preview["code"] == "gbrain_missing":
            return {"supported": False, "name": None, "code": "gbrain_missing"}
        result = preview.get("result")
        if isinstance(result, dict) and result.get("code") == UNSUPPORTED_CODE:
            continue
        # Any other answer (a plan, or a refusal about the target) means GBrain knows this harness
        return {"supported": True, "name": name, "code": "official"}
    return {"supported": False, "name": None, "code": "bridge"}
