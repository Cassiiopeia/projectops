"""Spec defaults: single source of every default value (config layer 1). Consumers copy before changing anything"""
from __future__ import annotations

from . import runtimes

# Role name of the one agent that designs, reviews and talks to the user
LEAD_ROLE_NAME = "lead"
# Model tiers, cheapest first (a kind needs its tier or any tier after it)
TIER_ORDER = ("low", "mid", "top")
# Kinds that read another task's handed-in work: one may start once the task it depends on is reported
REVIEW_KINDS = ("review", "ui-review")
# Worker modes: auto (open idle tab, else a new session, else a sub-agent), open-tabs (only idle tabs), spawn (only new
# sessions), subagent (only in-process sub-agents of the lead)
WORKER_MODE_AUTO = "auto"
WORKER_MODE_OPEN_TABS = "open-tabs"
WORKER_MODE_SPAWN = "spawn"
WORKER_MODE_SUBAGENT = "subagent"
WORKER_MODES = (WORKER_MODE_AUTO, WORKER_MODE_OPEN_TABS, WORKER_MODE_SPAWN, WORKER_MODE_SUBAGENT)

DEFAULTS = {
    # How fast quota is spent: generous | normal | saving (spend.py)
    "spend": "normal",
    # Pass the lead role on at this share of the five_hour usage window (%); None = by plan size
    "handoff_at": None,
    "handoff_at_by_plan": {"large": 95, "small": 90},
    # Profile alias > its own share
    "handoff_at_by_profile": {},
    # Also pass it on when the window would be full within this many minutes at the current speed; 0 = off
    "handoff_minutes_left": 15,
    # Share of the lead's profile kept away from workers (%); None = no reserve
    "reserve": {"lead": None},
    # succession: same-model | same-provider | allow-list; when_exhausted: wait | downgrade
    # allow: provider:model entries, most preferred first (the allow-list policy and the downgrade order)
    "lead": {"succession": "same-model", "allow": [], "when_exhausted": "wait",
             # The seated lead is refused foreground waiting; a foreground command may sleep or ask for at most this long
             "wait_guard": "on", "watch": "on", "on_limit": "wait", "transcript_for": [], "foreground_seconds": 20},
    # The lead hands over to a fresh session on its own profile once its context is this large: turns (lead steps) or transcript bytes
    "refresh_after": {"turns": 300, "bytes": 2000000},
    # Hard cap on parallel workers; None = limited only by overlap, usage, memory and review backlog
    "max_workers": None,
    # Reported but unreviewed tasks that pause new dispatch
    "review_backlog": 3,
    # The lead reviews a green diff itself up to this many changed lines
    # ... and a task may come back with points this often before the lead has to decide another way
    "review": {"light_max_lines": 150, "max_rounds": 3},
    # Minutes of running time a task of a kind may take before the lead is asked; a kind not listed has no limit
    "minutes": {},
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
    # Per runtime settings (runtimes.<name>.*): each adapter in runtimes/ owns its keys and defaults
    "runtimes": runtimes.default_settings(),
    # mode: how workers that need their own session start: auto | open-tabs | spawn | subagent (WORKER_MODES)
    # permissions: bypass (workers never stop at a permission prompt) | runtime-default
    # effort: thinking effort id every new worker starts with (low, medium, ...); None leaves it to the runtime
    # auto_next: on gives an idle worker the next ready task by itself (auto_next.py)
    "workers": {"mode": "auto", "max_model": None, "permissions": "bypass", "effort": None, "auto_next": "off"},
    # Agents on models with no subscription quota: [{alias, agent, model, tiers}] (unlimited.py); from your own settings only
    "unlimited_profiles": [],
    # Flow name > follow-up steps of a task, in order; a step listed in flow_commands is run by the CLI, any other by a worker
    "flows": {"deploy-first": ["merge", "release", "test-build", "e2e", "proof"], "hackathon": ["merge", "release"]},
    # Step name > command line ({issue}: the issue number). From your own settings only
    "flow_commands": {},
    # Project type (app: a pubspec.yaml; other) > the flow `add --kind implement` starts; None or "none": no flow
    "flow": {"app": None, "other": None},
    # Task kind > model tier
    "kinds": {
        "design": "top",
        "ui-design": "top",
        "ui-review": "top",
        "image": "mid",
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
        # A new worker waits while others run and this machine is this loaded or this full; 0 = off
        "max_load_per_core": 2.0,
        # How many workers may hold the heavy lock (builds, tests, video analysis) at once
        "heavy_slots": 1,
        "min_free_disk_gb": 5,
        "min_free_disk_gb_to_wake": 10,
    },
}
