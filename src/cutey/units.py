"""Value types shared across the model: durations and cue numbers."""

from __future__ import annotations

import math
import re
from typing import Annotated, Any

from pydantic import BeforeValidator, Field, PlainSerializer, WithJsonSchema

# --- Numbers that remember how they were written -----------------------------
#
# Cue numbers like "1.10" are strings, but YAML and JSON read an unquoted 1.10
# as the float 1.1. The loaders in cutey.io produce these subclasses instead,
# so validators can recover the original text.


class SourceFloat(float):
    source: str


class SourceInt(int):
    source: str


def float_with_source(text: str) -> SourceFloat:
    value = SourceFloat(text)
    value.source = text
    return value


def int_with_source(text: str) -> SourceInt:
    value = SourceInt(text)
    value.source = text
    return value


# --- Durations ---------------------------------------------------------------

_WITH_UNIT = re.compile(r"^\s*(\d+(?:\.\d*)?|\.\d+)\s*(ms|s|m|h)?\s*$")
_CLOCK = re.compile(r"^\s*(?:(\d+):)?(\d+):(\d+(?:\.\d*)?)\s*$")
_SCALE = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0, None: 1.0}


def parse_duration(value: Any) -> Any:
    """Read a duration in seconds.

    Accepts a number of seconds (5, 2.5), a number with a unit
    ("500ms", "5s", "2m", "1h") or a clock time ("1:23.5", "1:02:03").
    """
    if isinstance(value, bool):
        raise ValueError("expected a duration, got a boolean")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        if m := _WITH_UNIT.match(value):
            return float(m.group(1)) * _SCALE[m.group(2)]
        if m := _CLOCK.match(value):
            hours, minutes, seconds = m.groups()
            if float(seconds) >= 60 or (hours is not None and int(minutes) >= 60):
                raise ValueError(f"{value!r} is not a valid clock time")
            return int(hours or 0) * 3600 + int(minutes) * 60 + float(seconds)
        raise ValueError(
            f"cannot read {value!r} as a duration; use seconds (5, 2.5), "
            "a unit (500ms, 5s, 2m) or a clock time (1:23.5)"
        )
    return value  # let pydantic report the type error


def _dump_duration(value: float) -> float | int:
    return int(value) if value.is_integer() else value


Duration = Annotated[
    float,
    BeforeValidator(parse_duration),
    Field(ge=0, allow_inf_nan=False),
    PlainSerializer(_dump_duration, when_used="json"),
    WithJsonSchema(
        {
            "anyOf": [
                {"type": "number", "minimum": 0},
                {"type": "string"},
            ],
            "description": "Seconds (5, 2.5), with a unit (500ms, 5s, 2m) "
            "or a clock time (1:23.5).",
        }
    ),
]
"""A non-negative length of time, stored in seconds."""


# --- Cue numbers -------------------------------------------------------------


def _coerce_cue_number(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, bool):
        raise ValueError("expected a cue number, got a boolean")
    if isinstance(value, (int, float)):
        return getattr(value, "source", None) or str(value)
    if isinstance(value, str):
        return value.strip()
    return value


CueNumber = Annotated[
    str,
    BeforeValidator(_coerce_cue_number),
    WithJsonSchema(
        {
            "type": ["string", "number"],
            "description": "The number the operator sees, e.g. \"12\" or \"12.5\". "
            "Quote numbers like \"1.10\" so YAML keeps the trailing zero.",
        }
    ),
]
"""The operator-facing cue number. Always a string; may be empty."""


# --- Audio levels ------------------------------------------------------------

MAX_LEVEL_DB = 24.0

_LEVEL = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+|inf))\s*(?:db)?\s*$", re.IGNORECASE)


def parse_level(value: Any) -> Any:
    """Read a level in dB: a number, "-6dB", "-inf" or "-inf dB"."""
    if isinstance(value, bool):
        raise ValueError("expected a level in dB, got a boolean")
    if isinstance(value, str):
        m = _LEVEL.match(value)
        if not m:
            raise ValueError(f"cannot read {value!r} as a level; use dB (-6, \"-6dB\") or \"-inf\"")
        value = float(m.group(1))
    if isinstance(value, (int, float)):
        value = float(value)
        if math.isnan(value) or value == math.inf:
            raise ValueError("a level must be a number of dB or -inf")
        if value > MAX_LEVEL_DB:
            raise ValueError(
                f"{value:g} dB is above the +{MAX_LEVEL_DB:g} dB limit; levels are in dB "
                "(0 = unity gain), not percent"
            )
    return value


def _dump_level(value: float) -> float | int | str:
    if value == -math.inf:
        return "-inf"
    return int(value) if value.is_integer() else value


Level = Annotated[
    float,
    BeforeValidator(parse_level),
    PlainSerializer(_dump_level, when_used="json"),
    WithJsonSchema(
        {
            "anyOf": [
                {"type": "number", "maximum": MAX_LEVEL_DB},
                {"type": "string"},
            ],
            "description": "dB, where 0 is unity gain: -6, \"-6dB\" or \"-inf\" (silent).",
        }
    ),
]
"""An audio level in dB. -inf is silence."""


# --- Percentages -------------------------------------------------------------


def _strip_percent(value: Any) -> Any:
    if isinstance(value, str) and value.strip().endswith("%"):
        return value.strip()[:-1].strip()
    return value


Percent = Annotated[
    float,
    BeforeValidator(_strip_percent),
    Field(ge=0, le=100, allow_inf_nan=False),
    PlainSerializer(lambda v: int(v) if v.is_integer() else v, when_used="json"),
    WithJsonSchema(
        {
            "anyOf": [{"type": "number", "minimum": 0, "maximum": 100}, {"type": "string"}],
            "description": "0-100, e.g. 50 or \"50%\".",
        }
    ),
]
"""A percentage from 0 to 100."""


CueId = Annotated[str, Field(min_length=1, pattern=r"^\S+$")]
"""A stable identifier used for references between cues. No whitespace."""
