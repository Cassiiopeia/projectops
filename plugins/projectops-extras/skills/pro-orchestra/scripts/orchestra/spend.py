"""One level for how fast a run spends quota: it moves workers, review backlog, model ceiling and handoff point together

A preset replaces defaults only, so a value the owner set by hand still wins.
"""
from __future__ import annotations

SPEND_GENEROUS = "generous"
SPEND_NORMAL = "normal"
SPEND_SAVING = "saving"
SPEND_LEVELS = (SPEND_GENEROUS, SPEND_NORMAL, SPEND_SAVING)

PRESETS = {
    SPEND_GENEROUS: {"max_workers": None, "review_backlog": 6},
    SPEND_NORMAL: {},
    SPEND_SAVING: {"max_workers": 2, "review_backlog": 2, "workers": {"max_model": "sonnet"},
                   "handoff_at_by_plan": {"large": 90, "small": 85}},
}


def preset_of(user_layers) -> dict:
    """The preset of the last layer that names a known level; user_layers are the owner's own, lowest first"""
    level = SPEND_NORMAL
    for layer in user_layers:
        value = layer.get("spend") if isinstance(layer, dict) else None
        if value in SPEND_LEVELS:
            level = value
    return PRESETS[level]
