"""Triggers: conditions that start a cue wherever the playhead is.

A cue starts when the operator GOes on it, when the cue before it continues
into it (``continue``), or when any of its ``triggers`` fires. A trigger only
starts its cue; stopping or pausing other cues is the job of stop and pause
cues. Firing a triggered cue does not move the playhead.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Annotated, Any, ClassVar, Literal

from pydantic import BeforeValidator, Field, NonNegativeInt, field_validator, model_validator

from cutey.model.base_model import CuteyModel
from cutey.units import CueId, Duration


class TriggerBase(CuteyModel):
    dump_first: ClassVar[tuple[str, ...]] = ("type",)


# --- Hotkeys -----------------------------------------------------------------

_MODIFIERS = {
    "shift": "shift",
    "ctrl": "ctrl", "control": "ctrl",
    "alt": "alt", "option": "alt", "opt": "alt",
    "cmd": "cmd", "command": "cmd",
}
_MODIFIER_ORDER = ("ctrl", "alt", "shift", "cmd")
NAMED_KEYS = frozenset(
    {"space", "return", "enter", "tab", "escape", "delete", "backspace", "plus",
     "up", "down", "left", "right", "home", "end", "pageup", "pagedown"}
    | {f"f{i}" for i in range(1, 21)}
)


def normalize_key(value: Any) -> Any:
    """'Shift+T' -> 'shift+t'; modifiers in a fixed order: ctrl, alt, shift, cmd."""
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return value
    *modifiers, key = [part.strip().lower() for part in value.split("+")]
    if not key:
        raise ValueError(f"{value!r} has no key; write a literal plus as 'plus'")
    found = set()
    for modifier in modifiers:
        if modifier not in _MODIFIERS:
            raise ValueError(f"unknown modifier {modifier!r}; use shift, ctrl, alt or cmd")
        found.add(_MODIFIERS[modifier])
    if len(key) != 1 and key not in NAMED_KEYS:
        raise ValueError(
            f"unknown key {key!r}; use one character or a named key "
            "(space, return, tab, escape, delete, up, f1, ...)"
        )
    return "+".join([m for m in _MODIFIER_ORDER if m in found] + [key])


class HotkeyTrigger(TriggerBase):
    """Fires when a key (with optional modifiers) is pressed: 'shift+t', 'f5', 'space'."""

    type: Literal["hotkey"] = "hotkey"
    key: Annotated[str, BeforeValidator(normalize_key)]


# --- MIDI --------------------------------------------------------------------


class ValueRange(CuteyModel):
    """Matches values from min to max, inclusive."""

    min: NonNegativeInt = 0
    max: NonNegativeInt | None = None

    @model_validator(mode="after")
    def check_order(self) -> ValueRange:
        if self.max is not None and self.max < self.min:
            raise ValueError("max must be at least min")
        return self


ValueMatch = NonNegativeInt | Literal["any"] | ValueRange
"""A value to match: an exact number, 'any', or a range {min, max}."""


class MidiMessage(StrEnum):
    NOTE_ON = "note_on"
    NOTE_OFF = "note_off"
    CONTROL_CHANGE = "control_change"
    PROGRAM_CHANGE = "program_change"
    PITCH_BEND = "pitch_bend"


# Per message: (required field, optional fields); every other value field is refused.
_MIDI_FIELDS: dict[MidiMessage, tuple[str | None, tuple[str, ...]]] = {
    MidiMessage.NOTE_ON: ("note", ("velocity",)),
    MidiMessage.NOTE_OFF: ("note", ("velocity",)),
    MidiMessage.CONTROL_CHANGE: ("controller", ("value",)),
    MidiMessage.PROGRAM_CHANGE: ("program", ()),
    MidiMessage.PITCH_BEND: (None, ("value",)),
}
_MIDI_VALUE_FIELDS = ("note", "velocity", "controller", "value", "program")


def _match_limit(match: ValueMatch | None) -> int:
    """The largest number a match mentions (0 if none)."""
    if isinstance(match, int):
        return match
    if isinstance(match, ValueRange):
        return max(match.min, match.max or 0)
    return 0


class MidiTrigger(TriggerBase):
    """Fires on an incoming MIDI message.

    Fields by message: note_on / note_off take ``note`` and optional
    ``velocity``; control_change takes ``controller`` and optional ``value``;
    program_change takes ``program``; pitch_bend takes optional ``value``
    (0-16383). Values run 0-127 and may be a number, 'any' or {min, max}.
    """

    type: Literal["midi"] = "midi"
    message: MidiMessage
    channel: Annotated[int, Field(ge=1, le=16)] | Literal["any"] = "any"
    device: str | None = Field(None, description="Only from this MIDI device; any device if omitted.")
    note: ValueMatch | None = None
    velocity: ValueMatch | None = None
    controller: ValueMatch | None = None
    value: ValueMatch | None = None
    program: ValueMatch | None = None

    @model_validator(mode="after")
    def check_fields(self) -> MidiTrigger:
        required, optional = _MIDI_FIELDS[self.message]
        if required and getattr(self, required) is None:
            raise ValueError(f"a {self.message} trigger needs '{required}'")
        allowed = {required, *optional}
        extra = [f for f in _MIDI_VALUE_FIELDS if getattr(self, f) is not None and f not in allowed]
        if extra:
            raise ValueError(f"a {self.message} trigger doesn't take {', '.join(map(repr, extra))}")
        for name in _MIDI_VALUE_FIELDS:
            limit = 16383 if (self.message is MidiMessage.PITCH_BEND and name == "value") else 127
            if _match_limit(getattr(self, name)) > limit:
                raise ValueError(f"'{name}' must be 0-{limit}")
        return self


# --- Timecode ----------------------------------------------------------------

FRAME_RATES = (23.976, 24.0, 25.0, 29.97, 30.0)
_TIMECODE = re.compile(r"^(\d{1,2}):(\d{2}):(\d{2})[:;.](\d{2})$")


def _check_timecode(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    m = _TIMECODE.match(value.strip())
    if not m:
        raise ValueError(f"{value!r} is not a timecode; write HH:MM:SS:FF")
    hours, minutes, seconds, frames = map(int, m.groups())
    if hours > 23 or minutes > 59 or seconds > 59:
        raise ValueError(f"{value!r} is not a valid timecode")
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}:{frames:02d}"


Timecode = Annotated[str, BeforeValidator(_check_timecode)]
"""HH:MM:SS:FF. Frames are checked against the cue list's frame rate."""


def timecode_frames(timecode: str) -> int:
    return int(timecode.rsplit(":", 1)[1])


class TimecodeSettings(CuteyModel):
    """Where a cue list reads timecode from, for its cues' timecode triggers."""

    source: Literal["ltc", "mtc"] = "ltc"
    fps: float = Field(30.0, description="One of 23.976, 24, 25, 29.97, 30.")
    drop_frame: bool = False

    @field_validator("fps")
    @classmethod
    def check_fps(cls, fps: float) -> float:
        if fps not in FRAME_RATES:
            raise ValueError("fps must be one of 23.976, 24, 25, 29.97, 30")
        return fps

    @model_validator(mode="after")
    def check_drop_frame(self) -> TimecodeSettings:
        if self.drop_frame and self.fps != 29.97:
            raise ValueError("drop_frame only applies at 29.97 fps")
        return self

    @property
    def frames_per_second(self) -> int:
        """Frame numbers run from 0 to this minus one."""
        return round(self.fps)


class TimecodeTrigger(TriggerBase):
    """Fires when the cue list's timecode reaches a time."""

    type: Literal["timecode"] = "timecode"
    time: Timecode


# --- Wall clock --------------------------------------------------------------

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAY_NAMES = {name: day for day in DAYS for name in (day, {
    "mon": "monday", "tue": "tuesday", "wed": "wednesday", "thu": "thursday",
    "fri": "friday", "sat": "saturday", "sun": "sunday"}[day])}
_CLOCK = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")


def _check_clock(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    m = _CLOCK.match(value.strip())
    if not m:
        raise ValueError(f"{value!r} is not a time of day; write HH:MM or HH:MM:SS (24-hour)")
    hours, minutes, seconds = int(m[1]), int(m[2]), int(m[3] or 0)
    if hours > 23 or minutes > 59 or seconds > 59:
        raise ValueError(f"{value!r} is not a valid time of day")
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _check_day(value: Any) -> Any:
    if isinstance(value, str):
        day = _DAY_NAMES.get(value.strip().lower())
        if day is None:
            raise ValueError(f"unknown day {value!r}; use mon, tue, wed, thu, fri, sat or sun")
        return day
    return value


Day = Annotated[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"], BeforeValidator(_check_day)]


class WallClockTrigger(TriggerBase):
    """Fires at a time of day, on given days or every day."""

    type: Literal["wall_clock"] = "wall_clock"
    time: Annotated[str, BeforeValidator(_check_clock)] = Field(description="HH:MM or HH:MM:SS, 24-hour.")
    days: list[Day] | None = Field(None, description="Every day if omitted.")


# --- OSC ---------------------------------------------------------------------


class OscTrigger(TriggerBase):
    """Fires when an OSC message arrives at an address."""

    type: Literal["osc"] = "osc"
    address: str = Field(pattern=r"^/\S*$")


# --- Other cues --------------------------------------------------------------


class CueEvent(StrEnum):
    START = "start"
    END = "end"


class CueTrigger(TriggerBase):
    """Fires a time after another cue starts or ends.

    Unlike ``continue``, which links a cue to the one after it, this can
    link any two cues.
    """

    type: Literal["cue"] = "cue"
    cue: CueId
    event: CueEvent = CueEvent.END
    offset: Duration = 0.0


Trigger = Annotated[
    HotkeyTrigger | MidiTrigger | TimecodeTrigger | WallClockTrigger | OscTrigger | CueTrigger,
    Field(discriminator="type"),
]


class Retrigger(StrEnum):
    """What a cue does if started again while it is still running."""

    NONE = "none"
    """Ignore it."""
    RESTART = "restart"
    """Start again from the beginning."""
    STOP = "stop"
    PAUSE = "pause"
    """Pause; the next start resumes."""
    FADE_AND_STOP = "fade_and_stop"
    DEVAMP = "devamp"
    """Leave the current loop and play on to the end."""
