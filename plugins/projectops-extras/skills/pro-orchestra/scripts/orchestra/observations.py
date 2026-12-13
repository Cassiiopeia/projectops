"""Observations: what the runtime status calls answered, {agent id: "alive" | "gone" | "unreachable"}
The JSON comes from the caller, so it is checked here before the reaper changes anything
"""
from __future__ import annotations

import json
from typing import Union

from .brief import one_line
from .refusal import Refusal

ALIVE = "alive"
GONE = "gone"
# The worker's machine did not answer: nothing is known about the worker
UNREACHABLE = "unreachable"
OBSERVED_VALUES = (ALIVE, GONE, UNREACHABLE)
# Most caller-sent names echoed in an answer, each cut short (the answer stays small whatever was sent)
NAMES_SHOWN = 5
NAME_MAX_CHARACTERS = 40


def parse_observations(text: str) -> Union[dict, Refusal]:
    """JSON text > the checked observations, or bad_observed"""
    try:
        parsed = json.loads(text)
    except ValueError as error:
        return Refusal("bad_observed", {"problem": f"not JSON ({one_line(error, NAME_MAX_CHARACTERS * 2)})"})
    return check_observations(parsed)


def check_observations(parsed) -> Union[dict, Refusal]:
    """An object whose keys are agent ids and whose values are exactly alive, gone or unreachable; anything else is bad_observed"""
    if not isinstance(parsed, dict):
        return Refusal("bad_observed", {"problem": "it must be one JSON object of agent id and alive, gone or unreachable"})
    unusable = [key for key, value in parsed.items() if not isinstance(value, str) or value not in OBSERVED_VALUES]
    if unusable:
        shown = ", ".join(one_line(key, NAME_MAX_CHARACTERS) for key in unusable[:NAMES_SHOWN])
        more = f" and {len(unusable) - NAMES_SHOWN} more" if len(unusable) > NAMES_SHOWN else ""
        return Refusal("bad_observed", {"problem": f"values other than alive, gone or unreachable for: {shown}{more}"})
    return dict(parsed)
