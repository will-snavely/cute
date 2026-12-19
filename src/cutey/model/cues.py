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

from cutey.model.base import CueBase
from cutey.units import CueId, Duration


class MemoCue(CueBase):
    """Does nothing; holds a note for the operator."""

    type: Literal["memo"] = "memo"


class WaitCue(CueBase):
    """Waits for a duration, typically used to time an auto-follow."""

    type: Literal["wait"] = "wait"
    duration: Duration = 0.0


class _TargetingCue(CueBase):
    target: CueId = Field(description="Id of the cue or cue list this cue acts on.")


class StartCue(_TargetingCue):
    """Starts its target."""

    type: Literal["start"] = "start"


class StopCue(_TargetingCue):
    """Stops its target."""

    type: Literal["stop"] = "stop"


class PauseCue(_TargetingCue):
    """Pauses its target."""

    type: Literal["pause"] = "pause"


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
    MemoCue | WaitCue | StartCue | StopCue | PauseCue | GroupCue,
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
