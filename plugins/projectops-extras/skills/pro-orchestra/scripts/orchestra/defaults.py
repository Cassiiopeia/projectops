"""Spec defaults: single source of every default value (config layer 1). Consumers copy before changing anything"""
from __future__ import annotations

# Role name of the one agent that designs, reviews and talks to the user
LEAD_ROLE_NAME = "lead"
# Model tiers, cheapest first (a kind needs its tier or any tier after it)
TIER_ORDER = ("low", "mid", "top")

DEFAULTS = {
    # Pass the lead role on at this share of the five_hour usage window (%)
    "handoff_at": 90,
    # Share of the lead's profile kept away from workers (%); None = no reserve
    "reserve": {"lead": None},
    # succession: same-model | same-provider | allow-list; when_exhausted: wait | downgrade
    # allow: provider:model entries, most preferred first (the allow-list policy and the downgrade order)
    "lead": {"succession": "same-model", "allow": [], "when_exhausted": "wait"},
    # The lead hands over to a fresh session on its own profile once its context is this large: turns (lead steps) or transcript bytes
    "refresh_after": {"turns": 300, "bytes": 2000000},
    # Hard cap on parallel workers; None = limited only by overlap, usage, memory and review backlog
    "max_workers": None,
    # Reported but unreviewed tasks that pause new dispatch
    "review_backlog": 3,
    # The lead reviews a green diff itself up to this many changed lines
    "review": {"light_max_lines": 150},
    # Messages per task and pair without a status change before sends stop
    "loop_guard": {"max_messages_without_status_change": 4},
    # Failures before retrying on another model / before stopping the task
    "retry": {"other_model_after_failures": 2, "stop_after_failures": 3},
    # Spend a window that resets within this many minutes before it is lost
    "expiring_first_minutes": 60,
    # ... but only while it still has at least this many percentage points of room
    "expiring_min_room_percent": 10,
    # Minutes a claim holds without a heartbeat (each heartbeat renews it)
    "lease_minutes": 15,
    # Live agents left under a gone parent: adopt (hang them under the lead) | stop (answer with the calls that stop them)
    "reap": {"orphans": "adopt"},
    # Workers may open separate agent sessions (otherwise only the lead does)
    "allow_worker_sessions": False,
    # Commands no worker may run, listed in every worker brief (e.g. "device release --all")
    "forbid": [],
    "runtimes": {
        "paseo": {
            # Short model name > the id to use instead, e.g. {"sonnet": "claude-sonnet-5-5"} (empty: pass the short name)
            "models": {},
            # Session mode id of Paseo workers, e.g. acceptEdits (None: leave it to Paseo)
            "mode": None,
        },
    },
    # Task kind > model tier
    "kinds": {
        "design": "top",
        "ui-design": "top",
        "review": "top",
        "implement": "mid",
        "investigate": "mid",
        "verify": "mid",
        "ops": "low",
    },
    # Model tier > provider:model
    "tiers": {"top": "claude:opus", "mid": "claude:sonnet", "low": "claude:sonnet"},
    # Free memory (MB) this machine needs before a worker of that kind starts; a kind not listed needs none
    "machine": {
        "min_free_mb": {
            "design": 0,
            "ui-design": 0,
            "review": 0,
            "implement": 800,
            "investigate": 0,
            "verify": 1500,
            "ops": 0,
        },
    },
}
