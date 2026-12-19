"""Video: stages, displays, and the video and image cues.

Like audio, video output has a design layer and a venue layer:

- **Stages** are the show's logical canvases ("main screen", "cyc"), each
  with a size in pixels. Cues are placed on a stage.
- **Displays** are the physical outputs (projectors, screens) and say which
  region of which stage each one shows. Moving the show to another venue
  changes only the displays.

Geometry uses screen conventions throughout: pixels, x to the right, y
down. A cue's ``position`` is the offset of its center from the stage's
center; a display's ``region`` is a rectangle from the stage's top-left.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, ClassVar, Literal

from pydantic import (
    Field,
    NonNegativeInt,
    PositiveInt,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from cutey.model.audio import Name, PlaybackCue
from cutey.model.base import CuteyModel
from cutey.model.media import MediaCue
from cutey.units import Duration, Percent

LAYER_MAX = 1000


# --- Stages and displays -----------------------------------------------------


class Stage(CuteyModel):
    """A logical canvas cues are placed on."""

    dump_first: ClassVar[tuple[str, ...]] = ("id",)

    id: Name
    name: str = ""
    width: PositiveInt = Field(description="Pixels.")
    height: PositiveInt = Field(description="Pixels.")


class Region(CuteyModel):
    """A rectangle of a stage, in pixels from its top-left corner."""

    x: NonNegativeInt = 0
    y: NonNegativeInt = 0
    width: PositiveInt
    height: PositiveInt


class Display(CuteyModel):
    """A physical output, and the part of a stage it shows."""

    dump_first: ClassVar[tuple[str, ...]] = ("id",)

    id: Name
    name: str = Field("", description="The output's name as the computer shows it.")
    stage: Name
    region: Region | None = Field(None, description="The whole stage if omitted.")


class VideoSetup(CuteyModel):
    """The show's stages, and the displays that show them."""

    stages: list[Stage] = Field(default_factory=list)
    displays: list[Display] = Field(default_factory=list)

    def stage(self, id: str) -> Stage | None:
        return next((s for s in self.stages if s.id == id), None)

    def stage_for(self, stage_id: str | None) -> Stage | None:
        """The stage a cue plays on: the one it names, else the first."""
        if stage_id is not None:
            return self.stage(stage_id)
        return self.stages[0] if self.stages else None

    @model_validator(mode="after")
    def check_setup(self) -> VideoSetup:
        problems: list[str] = []
        for kind, items in (("stage", self.stages), ("display", self.displays)):
            ids = [item.id for item in items]
            for dup in sorted({i for i in ids if ids.count(i) > 1}):
                problems.append(f"duplicate {kind} id {dup!r}")
        for display in self.displays:
            stage = self.stage(display.stage)
            if stage is None:
                problems.append(f"display {display.id!r} shows unknown stage {display.stage!r}")
                continue
            r = display.region
            if r is not None and (r.x + r.width > stage.width or r.y + r.height > stage.height):
                problems.append(
                    f"display {display.id!r}: region goes outside stage {stage.id!r} "
                    f"({stage.width}x{stage.height})"
                )
        if problems:
            raise ValueError("; ".join(problems))
        return self


# --- Geometry ----------------------------------------------------------------


class Fit(StrEnum):
    """How a cue's media is sized to its stage, before ``scale`` applies."""

    FIT = "fit"
    """As large as fits, keeping its shape (may leave bars)."""
    FILL = "fill"
    """Covers the whole stage, keeping its shape (may crop)."""
    STRETCH = "stretch"
    """Covers the whole stage exactly (may distort)."""
    NONE = "none"
    """Native size: one media pixel per stage pixel."""


class Point(CuteyModel):
    """An offset in pixels: x to the right, y down."""

    x: float = 0.0
    y: float = 0.0


def _scale_shorthand(value: Any) -> Any:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return {"x": value, "y": value}
    return value


class Scale(CuteyModel):
    """A size multiplier; write one number for both directions, or {x, y}."""

    x: float = Field(1.0, gt=0)
    y: float = Field(1.0, gt=0)

    @model_validator(mode="before")
    @classmethod
    def shorthand(cls, value: Any) -> Any:
        return _scale_shorthand(value)

    @model_serializer(mode="wrap")
    def serialize_model(self, handler: SerializerFunctionWrapHandler, info: SerializationInfo) -> Any:
        """Write a uniform scale as one number."""
        data = handler(self)
        if self.uniform and isinstance(data, dict) and set(data) <= {"x", "y"}:
            return int(self.x) if self.x.is_integer() else self.x
        return data

    @property
    def uniform(self) -> bool:
        return self.x == self.y


# --- Cues --------------------------------------------------------------------


class VisualCue(MediaCue):
    """A cue that shows something on a stage: video and image cues."""

    stage: Name | None = Field(None, description="The stage to play on; the first stage if omitted.")
    layer: int | None = Field(
        None, ge=0, le=LAYER_MAX, description="Stacking order, 0-1000; higher is on top. Tool default if omitted."
    )
    opacity: Percent = 100.0
    fit: Fit = Fit.FIT
    position: Point = Field(default_factory=Point, description="Offset of the center from the stage's center.")
    scale: Scale = Field(default_factory=Scale, description="Applied after fit.")
    rotation: float = Field(0.0, description="Degrees clockwise.")


class VideoCue(PlaybackCue, VisualCue):
    """Plays a video file, with its sound."""

    type: Literal["video"] = "video"
    hold_last_frame: bool = Field(False, description="Keep showing the last frame when the video ends.")


class ImageCue(VisualCue):
    """Shows a still image."""

    type: Literal["image"] = "image"
    duration: Duration | None = Field(None, description="How long to show it; until stopped if omitted.")
