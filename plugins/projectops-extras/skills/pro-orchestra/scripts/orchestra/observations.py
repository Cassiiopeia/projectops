"""Observations: what the runtime status calls answered, {agent id: "alive" | "gone"}
The JSON comes from the caller, so it is checked here before the reaper changes anything
"""
from __future__ import annotations

import json
from typing import Union

from .brief import one_line
from .refusal import Refusal

ALIVE = "alive"
GONE = "gone"
OBSERVED_VALUES = (ALIVE, GONE)
# Most values named in a refusal, each cut short (the answer stays small whatever was sent)
PROBLEM_VALUES_SHOWN = 5
PROBLEM_VALUE_MAX_CHARACTERS = 40


def parse_observations(text: str) -> Union[dict, Refusal]:
    """JSON text > the checked observations, or bad_observed"""
    try:
        parsed = json.loads(text)
    except ValueError as error:
        return Refusal("bad_observed", {"problem": f"not JSON ({one_line(error, PROBLEM_VALUE_MAX_CHARACTERS * 2)})"})
    return check_observations(parsed)


def check_observations(parsed) -> Union[dict, Refusal]:
    """An object whose keys are agent ids and whose values are exactly alive or gone; anything else is bad_observed"""
    if not isinstance(parsed, dict):
        return Refusal("bad_observed", {"problem": "it must be one JSON object of agent id and alive or gone"})
    unusable = [key for key, value in parsed.items() if not isinstance(value, str) or value not in OBSERVED_VALUES]
    if unusable:
        shown = ", ".join(one_line(key, PROBLEM_VALUE_MAX_CHARACTERS) for key in unusable[:PROBLEM_VALUES_SHOWN])
        more = f" and {len(unusable) - PROBLEM_VALUES_SHOWN} more" if len(unusable) > PROBLEM_VALUES_SHOWN else ""
        return Refusal("bad_observed", {"problem": f"values other than alive or gone for: {shown}{more}"})
    return dict(parsed)
