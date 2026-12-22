"""Fields and behavior shared by every cue."""

from __future__ import annotations

from enum import StrEnum
from typing import ClassVar

from pydantic import Field

from cute.model.base_model import EXTENSION_PREFIX, CuteModel, new_id
from cute.model.triggers import Retrigger, Trigger
from cute.units import CueId, CueNumber, Duration

__all__ = [
    "EXTENSION_PREFIX",
    "ContinueMode",
    "CueBase",
    "CuteModel",
    "TargetingCue",
    "new_id",
]


class ContinueMode(StrEnum):
    """Whether starting this cue also starts the cue after it, and when."""

    NONE = "none"
    """The next cue waits for a GO."""
    AUTO_CONTINUE = "auto_continue"
    """The next cue starts post_wait seconds after this cue starts.
    (A lighting console's follow time.)"""
    AUTO_FOLLOW = "auto_follow"
    """The next cue starts post_wait seconds after this cue ends.
    (A lighting console's hang time.)"""


class CueBase(CuteModel):
    """Fields shared by every kind of cue.

    A cue starts when the operator GOes on it, when the cue before it
    continues into it, or when one of its triggers fires.
    """

    dump_first: ClassVar[tuple[str, ...]] = ("type", "id")

    id: CueId = Field(default_factory=new_id, description="Stable id used by references.")
    number: CueNumber = ""
    name: str = ""
    notes: str = ""
    color: str | None = Field(
        None,
        description="A color name or #rrggbb. QLab only has named colors: berry, blue, crimson, cyan, "
        "forest, gray, green, hot pink, indigo, lavender, magenta, midnight, olive, orange, peach, "
        "plum, purple, red, sky blue, yellow.",
    )
    armed: bool = True
    flagged: bool = False
    pre_wait: Duration = Field(0.0, description="Delay between the cue starting and it taking effect.")
    post_wait: Duration = Field(
        0.0,
        description="With continue: how long until the next cue starts, counted from this cue's "
        "start (auto_continue) or end (auto_follow).",
    )
    continue_mode: ContinueMode = Field(ContinueMode.NONE, alias="continue")
    triggers: list[Trigger] = Field(
        default_factory=list, description="Other things that start this cue; any one is enough."
    )
    retrigger: Retrigger | None = Field(
        None, description="What happens if the cue is started while running. The tool's default if omitted."
    )

    def label(self) -> str:
        """How messages name this cue: 'cue 12 "Rain"', 'cue 12', 'audio cue "Rain"' or 'audio cue <id>'."""
        return cue_label(self.number, self.name, getattr(self, "type", None), self.id)


def cue_label(
    number: object = None, name: object = None, type: object = None, id: object = None, where: str | None = None
) -> str:
    """Name a cue for a message by what it has: number and name, then type and name, then its id.

    ``where`` ("3rd in list 'Main'") stands in for the id when there's
    neither number nor name, e.g. for a cue in a file that couldn't be read.
    """
    number = str(number).strip() if number not in (None, "") else ""
    name = str(name).strip() if isinstance(name, str) else ""
    kind = f"{type} cue" if isinstance(type, str) and type else "cue"
    if number and name:
        return f'cue {number} "{name}"'
    if number:
        return f"cue {number}"
    if name:
        return f'{kind} "{name}"'
    if where:
        return f"{kind} ({where})"
    if id not in (None, ""):
        return f"{kind} {str(id)!r}"
    return kind


class TargetingCue(CueBase):
    """A cue that acts on another cue (or cue list)."""

    target: CueId = Field(description="Id of the cue or cue list this cue acts on.")
