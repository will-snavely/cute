"""The top-level show document."""

from __future__ import annotations

from collections.abc import Iterator
from typing import ClassVar, Literal

from pydantic import Field, model_validator

from cutey.model.audio import AudioCue, AudioSetup
from cutey.model.base import CuteyModel, new_id
from cutey.model.cues import Cue, FadeCue, GroupCue, iter_cues
from cutey.units import CueId

FORMAT_VERSION = 1


class CueList(CuteyModel):
    """An ordered list of cues with its own GO button."""

    dump_first: ClassVar[tuple[str, ...]] = ("id",)

    id: CueId = Field(default_factory=new_id)
    name: str = ""
    cues: list[Cue] = Field(default_factory=list)

    def walk(self) -> Iterator[Cue]:
        """Every cue in this list, depth first, including those inside groups."""
        return iter_cues(self.cues)


class Show(CuteyModel):
    """A complete show: everything needed to build a workspace in a tool."""

    dump_first: ClassVar[tuple[str, ...]] = ("cutey",)

    cutey: Literal[1] = Field(FORMAT_VERSION, description="File format version.")
    title: str = ""
    notes: str = ""
    audio: AudioSetup = Field(default_factory=AudioSetup)
    cue_lists: list[CueList] = Field(default_factory=list)

    def walk(self) -> Iterator[Cue]:
        """Every cue in the show, depth first, including those inside groups."""
        for cue_list in self.cue_lists:
            yield from cue_list.walk()

    def find(self, id: str) -> Cue | CueList | None:
        """The cue or cue list with this id, or None."""
        for cue_list in self.cue_lists:
            if cue_list.id == id:
                return cue_list
        return next((cue for cue in self.walk() if cue.id == id), None)

    def problems(self) -> list[str]:
        """Consistency problems across the whole show (empty if none).

        Checked when a show is loaded or constructed. Call this again after
        changing a show in place.
        """
        problems: list[str] = []
        ids: set[str] = set()
        numbers: dict[str, str] = {}

        for cue_list in self.cue_lists:
            if cue_list.id in ids:
                problems.append(f"duplicate id {cue_list.id!r}")
            ids.add(cue_list.id)

        for cue in self.walk():
            if cue.id in ids:
                problems.append(f"duplicate id {cue.id!r}")
            ids.add(cue.id)
            if cue.number:
                if cue.number in numbers:
                    problems.append(
                        f"cue number {cue.number!r} is used twice "
                        f"(ids {numbers[cue.number]!r} and {cue.id!r})"
                    )
                else:
                    numbers[cue.number] = cue.id

        for cue in self.walk():
            target = getattr(cue, "target", None)
            if target is None:
                continue
            if target == cue.id:
                problems.append(f"{cue.label()} targets itself")
            elif target not in ids:
                problems.append(f"{cue.label()} targets unknown id {target!r}")

        problems.extend(self._audio_problems())
        return problems

    def _audio_problems(self) -> list[str]:
        problems: list[str] = []
        for cue in self.walk():
            if isinstance(cue, FadeCue):
                target = self.find(cue.target)
                if target is not None and not isinstance(target, (AudioCue, GroupCue)):
                    problems.append(f"{cue.label()} can only fade an audio or group cue")
            if not isinstance(cue, (AudioCue, FadeCue)):
                continue
            for output_id, send in cue.outputs.items():
                output = self.audio.output(output_id)
                if output is None:
                    problems.append(f"{cue.label()} sends to unknown audio output {output_id!r}")
                    continue
                for channel, sources in (send.matrix or {}).items():
                    if channel not in output.channels:
                        problems.append(
                            f"{cue.label()}: audio output {output_id!r} has no channel {channel!r}"
                        )
                    file_channels = getattr(cue, "file_channels", None)
                    if file_channels and any(src > file_channels for src in sources):
                        problems.append(
                            f"{cue.label()}: routes a file channel above {file_channels}, "
                            "the file's channel count"
                        )
        return problems

    @model_validator(mode="after")
    def check_references(self) -> Show:
        if problems := self.problems():
            raise ValueError("; ".join(problems))
        return self
