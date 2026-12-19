"""The top-level show document."""

from __future__ import annotations

from collections.abc import Iterator
from typing import ClassVar, Literal

from pydantic import Field, model_validator

from cutey.model.base import CuteyModel, new_id
from cutey.model.cues import Cue, iter_cues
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

        return problems

    @model_validator(mode="after")
    def check_references(self) -> Show:
        if problems := self.problems():
            raise ValueError("; ".join(problems))
        return self
