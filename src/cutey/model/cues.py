"""The cue types.

Each cue type is a model with a ``type`` literal; ``Cue`` is the union of all
of them, told apart by that field. Add a new type by defining its class here
and adding it to ``Cue``.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field

from cutey.model.audio import AudioCue, Sends
from cutey.model.base import CueBase, TargetingCue
from cutey.units import Duration, Level


class MemoCue(CueBase):
    """Does nothing; holds a note for the operator."""

    type: Literal["memo"] = "memo"


class WaitCue(CueBase):
    """Waits for a duration, typically used to time an auto-follow."""

    type: Literal["wait"] = "wait"
    duration: Duration = 0.0


class StartCue(TargetingCue):
    """Starts its target."""

    type: Literal["start"] = "start"


class StopCue(TargetingCue):
    """Stops its target."""

    type: Literal["stop"] = "stop"


class PauseCue(TargetingCue):
    """Pauses its target."""

    type: Literal["pause"] = "pause"


class FadeCurve(StrEnum):
    S_CURVE = "s_curve"
    LINEAR = "linear"


class FadeMode(StrEnum):
    ABSOLUTE = "absolute"
    """Fade to the given levels."""
    RELATIVE = "relative"
    """Change levels by the given amounts."""


class FadeCue(TargetingCue):
    """Changes the levels (and optionally the rate) of a playing cue over time.

    Only what is given changes: ``level`` fades the target's main level,
    ``outputs`` fades its output levels and crosspoints. Leave them out to
    leave those levels alone.
    """

    type: Literal["fade"] = "fade"
    duration: Duration = 5.0
    curve: FadeCurve = FadeCurve.S_CURVE
    mode: FadeMode = FadeMode.ABSOLUTE
    level: Level | None = None
    outputs: Sends = Field(default_factory=dict)
    rate: float | None = Field(None, gt=0)
    stop_target_when_done: bool = False


class GroupMode(StrEnum):
    TIMELINE = "timeline"
    """Start all children at once, each offset by its own pre-wait."""
    START_FIRST_AND_ENTER = "start_first_and_enter"
    """Start the first child and move the playhead into the group."""
    START_FIRST = "start_first"
    """Start the first child and move the playhead past the group."""
    START_RANDOM = "start_random"
    """Start one child chosen at random."""
    PLAYLIST = "playlist"
    """Play children one after another."""


class GroupCue(CueBase):
    """Contains other cues."""

    type: Literal["group"] = "group"
    mode: GroupMode = GroupMode.TIMELINE
    cues: list[Cue] = Field(default_factory=list)


Cue = Annotated[
    MemoCue | WaitCue | StartCue | StopCue | PauseCue | GroupCue | AudioCue | FadeCue,
    Field(discriminator="type"),
]
"""Any cue."""

GroupCue.model_rebuild()


def iter_cues(cues: Iterable[Cue]) -> Iterator[Cue]:
    """Every cue in ``cues``, depth first, including those inside groups."""
    for cue in cues:
        yield cue
        if isinstance(cue, GroupCue):
            yield from iter_cues(cue.cues)
