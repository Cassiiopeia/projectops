"""Unlimited profiles: an agent on a model that costs no subscription quota (a self-hosted or company gateway model)
Declared in the user's own config (orchestra.unlimited_profiles), never in version.yml. usage-guard never reads them, so they
are always usable; for the tiers they declare they are chosen before any quota profile
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from .defaults import TIER_ORDER
from .runtimes.base import IDENTIFIER_PATTERN

UNLIMITED_KEY = "unlimited_profiles"
LIMIT_KEYS = ("max_sessions", "max_sessions_per_lead")
SLOTS_URL_KEY = "slots_url"
ENTRY_KEYS = ("alias", "agent", "model", "tiers", *LIMIT_KEYS, SLOTS_URL_KEY)
# A server is only asked on this computer: no host name from a config can send a request elsewhere
SLOTS_URL_PATTERN = re.compile(r"http://(?:127\.0\.0\.1|localhost|\[::1\]):\d{1,5}(?:/[A-Za-z0-9._/-]*)?")
# Tiers an entry serves when it names none: cheap work only, until the owner says the model can do more
DEFAULT_TIERS = ("low",)
# The usage-guard alias form <provider>:.<folder>: an unlimited alias must never be mistaken for one
USAGE_GUARD_ALIAS_MARKER = ":."
# A model id goes to the agent unchanged: no whitespace or quotes, at most this long
MODEL_PATTERN = re.compile(r"[^\s'\"`$\\]{1,200}")


@dataclass(frozen=True)
class UnlimitedProfile:
    """alias: the name dispatch, the ledger and accounts_allowed use; agent: the runtime's agent id (omp, pi);
    model: the agent's own model id, passed to it as it is; tiers: the tiers it may serve
    max_sessions: workers at once on this computer; max_sessions_per_lead: of one run (None: no limit)
    slots_url: the local server's page that reports its slot count (None: not asked)
    """
    alias: str
    agent: str
    model: str
    tiers: tuple = DEFAULT_TIERS
    max_sessions: Optional[int] = None
    max_sessions_per_lead: Optional[int] = None
    slots_url: Optional[str] = None

    @property
    def qualified_model(self) -> str:
        """<agent>:<model>, the provider:model form the rest of the package records"""
        return f"{self.agent}:{self.model}"


def configured(effective) -> tuple:
    """(usable profiles in config order, problems) from orchestra.unlimited_profiles; nothing configured gives ([], [])"""
    return parsed(effective.get(UNLIMITED_KEY))


def parsed(entries) -> tuple:
    """configured for a list of entries"""
    if entries is None:
        return [], []
    if not isinstance(entries, list):
        return [], [f"{UNLIMITED_KEY} is a list of entries"]
    profiles, problems, aliases = [], [], set()
    for position, entry in enumerate(entries, start=1):
        problem = entry_problem(entry)
        if problem is None and entry["alias"] in aliases:
            problem = f"alias {entry['alias']} is used twice"
        if problem:
            problems.append(f"{UNLIMITED_KEY} entry {position}: {problem}")
            continue
        aliases.add(entry["alias"])
        profiles.append(UnlimitedProfile(entry["alias"], entry["agent"], entry["model"],
                                         tuple(entry.get("tiers") or DEFAULT_TIERS),
                                         *(entry.get(key) for key in LIMIT_KEYS), slots_url=entry.get(SLOTS_URL_KEY)))
    return profiles, problems


def entry_problem(entry) -> Optional[str]:
    """Why an entry cannot be used, or None"""
    if not isinstance(entry, dict):
        return "an entry is a mapping of alias, agent, model and tiers"
    unknown = sorted(set(entry) - set(ENTRY_KEYS))
    if unknown:
        return f"unknown keys {', '.join(unknown)}"
    for key in ("alias", "agent"):
        if not isinstance(entry.get(key), str) or not IDENTIFIER_PATTERN.fullmatch(entry[key]):
            return f"{key} has letters, digits and . _ / : @ - only"
    if USAGE_GUARD_ALIAS_MARKER in entry["alias"]:
        return f"alias {entry['alias']} looks like a usage-guard profile alias"
    if not isinstance(entry.get("model"), str) or not MODEL_PATTERN.fullmatch(entry["model"]):
        return "model is the agent's own model id, without spaces or quotes"
    tiers = entry.get("tiers", list(DEFAULT_TIERS))
    if not isinstance(tiers, list) or not tiers or any(tier not in TIER_ORDER for tier in tiers):
        return f"tiers is a list of {', '.join(TIER_ORDER)}"
    for key in LIMIT_KEYS:
        value = entry.get(key, 1)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            return f"{key} is a whole number, 1 or more (leave it out for no limit)"
    url = entry.get(SLOTS_URL_KEY)
    if url is not None and not (isinstance(url, str) and SLOTS_URL_PATTERN.fullmatch(url)):
        return f"{SLOTS_URL_KEY} is http://127.0.0.1:<port>/<path>, on this computer only"
    return None


def find(effective, alias: Optional[str]) -> Optional[UnlimitedProfile]:
    """The configured unlimited profile with this alias, or None"""
    return next((profile for profile in configured(effective)[0] if profile.alias == alias), None) if alias else None


def serving_tier(kind_tier: str, max_tier: Optional[str]) -> str:
    """The tier the work is served at: the kind's tier, lowered to the ceiling when there is one"""
    return min(kind_tier, max_tier, key=TIER_ORDER.index) if max_tier else kind_tier
