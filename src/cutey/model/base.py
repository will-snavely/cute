"""Fields and behavior shared by every cue."""

from __future__ import annotations

from enum import StrEnum
from typing import ClassVar

from pydantic import Field

from cutey.model.base_model import EXTENSION_PREFIX, CuteyModel, new_id
from cutey.model.triggers import Retrigger, Trigger
from cutey.units import CueId, CueNumber, Duration

__all__ = [
    "EXTENSION_PREFIX",
    "ContinueMode",
    "CueBase",
    "CuteyModel",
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


class CueBase(CuteyModel):
    """Fields shared by every kind of cue.

    A cue starts when the operator GOes on it, when the cue before it
    continues into it, or when one of its triggers fires.
    """

    dump_first: ClassVar[tuple[str, ...]] = ("type", "id")

    id: CueId = Field(default_factory=new_id, description="Stable id used by references.")
    number: CueNumber = ""
    name: str = ""
    notes: str = ""
    color: str | None = Field(None, description="A color name or #rrggbb.")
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
        """A short description for messages: 'cue 12' or 'memo cue <id>'."""
        if self.number:
            return f"cue {self.number}"
        return f"{getattr(self, 'type', 'unknown')} cue {self.id!r}"


class TargetingCue(CueBase):
    """A cue that acts on another cue (or cue list)."""

    target: CueId = Field(description="Id of the cue or cue list this cue acts on.")
