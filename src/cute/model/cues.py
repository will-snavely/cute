"""The cue types.

Each cue type is a model with a ``type`` literal; ``Cue`` is the union of all
of them, told apart by that field. Add a new type by defining its class here
and adding it to ``Cue``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field

from cute.model.audio import AudioCue, Sends
from cute.model.base import CueBase, TargetingCue
from cute.model.lighting import LightCue
from cute.model.video import ImageCue, Point, Scale, VideoCue
from cute.units import Duration, Level, Percent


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
    """Changes a playing cue's sound or picture over time.

    Only what is given changes; leave a field out to leave it alone.

    - Sound (audio and video targets): ``level`` (main level) and
      ``outputs`` (output levels and crosspoints).
    - Picture (video and image targets): ``opacity``, ``position``,
      ``scale`` and ``rotation``.
    - ``rate`` for audio and video targets.

    A group target fades every cue in it.
    """

    type: Literal["fade"] = "fade"
    duration: Duration = 5.0
    curve: FadeCurve = FadeCurve.S_CURVE
    mode: FadeMode = FadeMode.ABSOLUTE
    level: Level | None = None
    outputs: Sends = Field(default_factory=dict)
    opacity: Percent | None = None
    position: Point | None = None
    scale: Scale | None = None
    rotation: float | None = None
    rate: float | None = Field(None, gt=0)
    stop_target_when_done: bool = False

    @property
    def fades_sound(self) -> bool:
        return self.level is not None or bool(self.outputs)

    @property
    def fades_picture(self) -> bool:
        return any(v is not None for v in (self.opacity, self.position, self.scale, self.rotation))


class ScriptLanguage(StrEnum):
    LUAU = "luau"
    """Luau (https://luau.org), the sandboxed dialect of Lua."""


SCRIPT_MAX_LENGTH = 65536
"""The longest a script's code may be, in characters."""

_LUA_ARG = r"""(?:"(?P<{n}d>[^"\\\n]*)"|'(?P<{n}s>[^'\\\n]*)')"""
_LUA_SCAN = re.compile(
    r"--\[(?P<c>=*)\[.*?\](?P=c)\]"  # a long comment
    r"|--[^\n]*"  # a comment
    r"|\[(?P<l>=*)\[.*?\](?P=l)\]"  # a long string
    r"|(?<![\w.:])show\s*\.\s*(?P<fn>\w+)\s*\(\s*" + _LUA_ARG.format(n="a")
    + r"(?:\s*,\s*" + _LUA_ARG.format(n="b") + r")?"
    r"""|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'""",  # any other string
    re.DOTALL,
)


class ScriptCue(CueBase):
    """Runs a short script that drives the show (RUNTIME.md §4.4).

    A script can do only what the operator's controls and other cues can:
    GO, start, stop, pause and resume cues, move a playhead, and ask what
    is running, with ``math.random`` for chance. It has no files, network,
    clock or programs, runs in no show time, and is cut off if it runs
    too long.
    """

    type: Literal["script"] = "script"
    language: ScriptLanguage = ScriptLanguage.LUAU
    code: str = Field(
        "",
        max_length=SCRIPT_MAX_LENGTH,
        description="The script. It sees the show through the `show` table: "
        "show.go(list), show.start(id), show.stop(id), show.pause(id), show.resume(id), "
        "show.standby(list, cue), show.state(id), show.cues(id), show.log(...).",
    )

    def show_calls(self) -> list[tuple[str, tuple[str, ...]]]:
        """The ``show`` calls whose first arguments are plain string literals:
        ``(function, (id, ...))``, in order. Comments and other strings are
        skipped; ids built at run time can't be seen."""
        found: list[tuple[str, tuple[str, ...]]] = []
        for m in _LUA_SCAN.finditer(self.code):
            if m.group("fn") is None:
                continue  # a comment or a string
            args = tuple(
                v for v in (m.group("ad") if m.group("ad") is not None else m.group("as"),
                            m.group("bd") if m.group("bd") is not None else m.group("bs"))
                if v is not None
            )
            found.append((m.group("fn"), args))
        return found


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
    MemoCue | WaitCue | StartCue | StopCue | PauseCue | GroupCue | AudioCue | VideoCue | ImageCue | FadeCue
    | LightCue | ScriptCue,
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
