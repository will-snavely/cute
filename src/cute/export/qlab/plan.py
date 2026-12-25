"""Turn a show into a QLab plan: the steps that build it in a workspace.

The plan doesn't depend on how it reaches QLab. ``applescript.py`` renders it
as a script; an OSC sender can follow the same plan later.

How the show maps onto QLab:

- Every cue list becomes a new QLab cue list; every cue a new cue.
- Cues are created first, then targets are set (so a cue can target one
  that comes later), then every cue is moved into its list or group.
- Each audio device becomes a QLab audio output patch. Its cue outputs are
  the output channels the device carries, in the order the show lists
  them. With no devices, one patch carries every output channel.
- QLab's level matrix: row 0 is the main and output levels, column 0 the
  main and input levels; row r, column c is the crosspoint from file
  channel r to cue output c.
"""

from __future__ import annotations

import dataclasses
import math
import posixpath
from dataclasses import dataclass, field
from pathlib import Path

from cute.export.notes import ExportNote
from cute.media import probe_channels
from cute.model import (
    AudioDevice,
    Display,
    Fit,
    ImageCue,
    MediaCue,
    PlaybackCue,
    Stage,
    VideoCue,
    VideoSetup,
    VisualCue,
    AudioSetup,
    ContinueMode,
    FadeCue,
    FadeCurve,
    FadeMode,
    GroupCue,
    Show,
    TargetingCue,
    WaitCue,
    iter_cues,
)
from cute.model.cues import Cue, ScriptCue
from cute.model.lighting import LightCue

SILENT = -math.inf

# --- Values ------------------------------------------------------------------


@dataclass(frozen=True)
class Enum:
    """A QLab enumeration constant, e.g. auto_continue."""

    name: str


@dataclass(frozen=True)
class CueRef:
    """Another cue or cue list made by the plan."""

    var: str


@dataclass(frozen=True)
class MediaFile:
    """A media file, relative to the show folder."""

    path: str


Value = str | bool | int | float | Enum | CueRef | MediaFile

# --- Steps -------------------------------------------------------------------


@dataclass(frozen=True)
class Comment:
    text: str


@dataclass(frozen=True)
class MakeCueList:
    var: str


@dataclass(frozen=True)
class MakeCue:
    var: str
    qtype: str


@dataclass(frozen=True)
class SetProperty:
    """Set a property. ``prop`` is one of PROPERTIES."""

    var: str
    prop: str
    value: Value


@dataclass(frozen=True)
class SetLevel:
    var: str
    row: int
    column: int
    db: float


@dataclass(frozen=True)
class Move:
    """Move a cue to the end of a cue list or group."""

    var: str
    parent: str


Step = Comment | MakeCueList | MakeCue | SetProperty | SetLevel | Move

PROPERTIES = (
    "number", "name", "notes", "color", "armed", "flagged", "pre_wait", "post_wait",
    "continue_mode", "target", "duration", "mode", "file", "start_time", "end_time",
    "play_count", "infinite_loop", "rate", "preserve_pitch", "patch",
    "stop_target_when_done", "audio_fade_mode",
    # video
    "stage", "layer", "opacity", "fill_stage", "fill_style", "translation_x", "translation_y",
    "scale_x", "scale_y", "preserve_aspect_ratio", "hold_at_end",
    "do_opacity", "do_translation", "do_scale", "do_rotation", "rotation_type", "rotation",
    "video_fade_mode",
)


# --- The plan ----------------------------------------------------------------


@dataclass
class QLabPatch:
    """A QLab audio output patch the show needs."""

    name: str | None
    """The patch's name in QLab; None means the workspace's default patch."""
    device: AudioDevice | None
    columns: list[tuple[str, str]]
    """Cue outputs 1, 2, ... as (output id, channel)."""
    labels: list[str]
    """Cue outputs 1, 2, ... as the show refers to them: 'mains.L', 'sub'."""
    routes: dict[tuple[str, str], list[int]] = field(default_factory=dict)

    def column(self, output_id: str, channel: str) -> int | None:
        try:
            return self.columns.index((output_id, channel)) + 1
        except ValueError:
            return None


@dataclass
class QLabStage:
    """A QLab stage the show needs."""

    name: str
    """The stage's name in QLab."""
    stage: Stage
    displays: list[Display]


QLAB_COLORS = (
    "berry", "blue", "crimson", "cyan", "forest", "gray", "green", "hot pink", "indigo", "lavender",
    "magenta", "midnight", "olive", "orange", "peach", "plum", "purple", "red", "sky blue", "yellow",
)
"""QLab 5's cue color names (OSC dictionary, colorName). QLab takes no RGB colors."""


PlanWarning = ExportNote


@dataclass
class QLabPlan:
    title: str
    steps: list[Step]
    patches: list[QLabPatch]
    notes: list[PlanWarning]
    cue_count: int
    media_dir: str = "media"
    """The show's media_dir, for rebasing paths onto a media folder."""
    stages: list[QLabStage] = field(default_factory=list)
    cue_vars: dict[str, PlanWarning] = field(default_factory=dict)
    """Script variable -> the cue it holds (as a note with no message), for warnings about steps."""

    @property
    def warnings(self) -> list[str]:
        """The notes as lines for people: 'cue 12 "Rain": ...'."""
        return [str(note) for note in self.notes]

    def relative_to_media_dir(self) -> QLabPlan:
        """A copy whose media paths start at the show's media_dir, not the show folder.

        media/thunder.wav -> thunder.wav. A path outside media_dir keeps its
        place relative to it (fx/boom.wav -> ../fx/boom.wav), with a warning.
        """
        base = posixpath.normpath(self.media_dir)
        steps: list[Step] = []
        notes = list(self.notes)
        warned: set[str] = set()
        for step in self.steps:
            if isinstance(step, SetProperty) and isinstance(step.value, MediaFile):
                path = step.value.path
                rel = posixpath.relpath(posixpath.normpath(path), base)
                if rel.startswith("..") and path not in warned:
                    warned.add(path)
                    owner = self.cue_vars.get(step.var, PlanWarning(""))
                    notes.append(
                        PlanWarning(
                            f"{path} is outside media_dir {self.media_dir!r}; it will be looked "
                            f"for at {rel} from the media folder",
                            owner.cue_id,
                            owner.cue,
                        )
                    )
                step = dataclasses.replace(step, value=MediaFile(rel))
            steps.append(step)
        return dataclasses.replace(self, steps=steps, notes=notes)

    @property
    def uses_media(self) -> bool:
        return any(isinstance(s, SetProperty) and isinstance(s.value, MediaFile) for s in self.steps)

    def setup_sheet(self) -> list[str]:
        """What to set up by hand in QLab before running: audio patches and video stages."""
        lines: list[str] = []
        if self.patches:
            lines.append("Audio output patches (Workspace Settings > Audio):")
        for patch in self.patches:
            if patch.name is None:
                lines.append(f"  The workspace's default patch, with {len(patch.columns)} cue outputs:")
            else:
                device = f", device {patch.device.name!r}" if patch.device and patch.device.name else ""
                lines.append(f"  Patch {patch.name!r}{device}, with {len(patch.columns)} cue outputs:")
            for i, (column, label) in enumerate(zip(patch.columns, patch.labels), 1):
                dests = patch.routes.get(column)
                to = f" -> device output {', '.join(map(str, dests))}" if dests else ""
                lines.append(f"    cue output {i}: {label}{to}")
        if self.stages:
            lines.append("Video stages (Workspace Settings > Video):")
        for s in self.stages:
            title = f" ({s.stage.name})" if s.stage.name else ""
            lines.append(f"  Stage {s.name!r}{title}, {s.stage.width} x {s.stage.height}:")
            if not s.displays:
                lines.append("    (no displays given)")
            for d in s.displays:
                device = f" {d.name!r}" if d.name else f" {d.id!r}"
                r = d.region
                part = (
                    f"the region at {r.x},{r.y} sized {r.width} x {r.height}" if r else "the whole stage"
                )
                lines.append(f"    output{device} shows {part}")
        return lines


def build_plan(show: Show, base_dir: str | Path | None = None) -> QLabPlan:
    """Plan how to build ``show`` in QLab.

    ``base_dir`` is the show file's folder, used to read media files'
    channel counts when cues don't give ``file_channels``.
    """
    return _Builder(show, Path(base_dir) if base_dir is not None else None).build()


def _channel_label(setup: AudioSetup, output_id: str, channel: str) -> str:
    """'mains.L', or just 'sub' for a one-channel output."""
    output = setup.output(output_id)
    if output is not None and len(output.channels) == 1:
        return output_id
    return f"{output_id}.{channel}"


def _patches(setup: AudioSetup) -> list[QLabPatch]:
    if not setup.outputs:
        return []
    every = [(o.id, ch) for o in setup.outputs for ch in o.channels]

    def patch(name, device, columns, routes):
        labels = [_channel_label(setup, *c) for c in columns]
        return QLabPatch(name=name, device=device, columns=columns, labels=labels, routes=routes)

    if not setup.devices:
        return [patch(None, None, every, {})]
    patches = []
    for device in setup.devices:
        routes = setup.device_routes(device)
        ext = device.extension("qlab")
        name = ext.get("patch") if isinstance(ext, dict) and ext.get("patch") else device.id
        patches.append(patch(str(name), device, [c for c in every if c in routes], routes))
    return patches


def _stage_name(stage: Stage) -> str:
    """A stage's name in QLab: x-qlab.stage if given, else its id."""
    ext = stage.extension("qlab")
    return str(ext["stage"]) if isinstance(ext, dict) and ext.get("stage") else stage.id


def _stages(setup: VideoSetup) -> list[QLabStage]:
    return [
        QLabStage(_stage_name(s), s, [d for d in setup.displays if d.stage == s.id])
        for s in setup.stages
    ]


_CONTINUE = {
    ContinueMode.AUTO_CONTINUE: "auto_continue",
    ContinueMode.AUTO_FOLLOW: "auto_follow",
}


class _Builder:
    def __init__(self, show: Show, base_dir: Path | None) -> None:
        self.show = show
        self.base_dir = base_dir
        self.steps: list[Step] = []
        self.notes: list[PlanWarning] = []
        self.vars: dict[str, str] = {}
        self.patches = _patches(show.audio)
        self._cue_patch: dict[str, QLabPatch | None] = {}
        self._file_channels: dict[str, int | None] = {}

    # --- helpers

    def warn(self, cue: Cue, message: str) -> None:
        self.notes.append(PlanWarning(message, cue.id, cue.label()))

    def set(self, var: str, prop: str, value: Value) -> None:
        assert prop in PROPERTIES, prop
        self.steps.append(SetProperty(var, prop, value))

    def level(self, var: str, row: int, column: int, db: float) -> None:
        self.steps.append(SetLevel(var, row, column, db))

    # --- the whole show

    def build(self) -> QLabPlan:
        for output in self.show.audio.outputs:
            for channel in output.channels:
                if self.patches and not any(p.column(output.id, channel) for p in self.patches):
                    self.notes.append(
                        PlanWarning(
                            f"audio output {_channel_label(self.show.audio, output.id, channel)} is not routed on any device"
                        )
                    )

        for i, cue_list in enumerate(self.show.cue_lists, 1):
            var = f"L{i}"
            self.vars[cue_list.id] = var
            self.steps.append(Comment(f"Cue list {cue_list.name or cue_list.id}"))
            self.steps.append(MakeCueList(var))
            if cue_list.name:
                self.set(var, "name", cue_list.name)
            if cue_list.timecode is not None:
                self.notes.append(
                    PlanWarning(
                        f"cue list {cue_list.name or cue_list.id!r}: timecode settings aren't "
                        "exported to QLab yet; set them by hand"
                    )
                )

        cues = list(self.show.walk())
        for i, cue in enumerate(cues, 1):
            self.vars[cue.id] = f"c{i}"
        for cue in cues:
            self.cue(cue)

        targeting = [c for c in cues if isinstance(c, TargetingCue)]
        if targeting:
            self.steps.append(Comment("Targets"))
            for cue in targeting:
                self.set(self.vars[cue.id], "target", CueRef(self.vars[cue.target]))

        if cues:
            self.steps.append(Comment("Move cues into their lists and groups"))
            for cue_list in self.show.cue_lists:
                self.place(cue_list.cues, self.vars[cue_list.id])

        return QLabPlan(
            title=self.show.title,
            steps=self.steps,
            patches=self.patches,
            notes=self.notes,
            cue_vars={self.vars[c.id]: PlanWarning("", c.id, c.label()) for c in cues},
            cue_count=len(cues),
            media_dir=self.show.media_dir,
            stages=_stages(self.show.video),
        )

    def place(self, cues: list[Cue], parent: str) -> None:
        for cue in cues:
            self.steps.append(Move(self.vars[cue.id], parent))
            if isinstance(cue, GroupCue):
                self.place(cue.cues, self.vars[cue.id])

    # --- one cue

    def cue(self, cue: Cue) -> None:
        var = self.vars[cue.id]
        self.steps.append(Comment(cue.label()))
        if isinstance(cue, LightCue):
            self.steps.append(MakeCue(var, "memo"))
            self.warn(cue, "light cues aren't exported to QLab yet; it's a memo cue there, so its number and timing are kept")
        elif isinstance(cue, ScriptCue):
            self.steps.append(MakeCue(var, "memo"))
            self.warn(
                cue,
                "QLab can't run cute's Luau scripts; it's a memo cue there, so its number and timing are kept "
                "(do what the script does with QLab's own cues)",
            )
        else:
            self.steps.append(MakeCue(var, cue.type))
        self.set(var, "number", cue.number)  # also clears QLab's automatic number
        if cue.name:
            self.set(var, "name", cue.name)
        if cue.notes:
            self.set(var, "notes", cue.notes)
        if cue.color:
            color = " ".join(cue.color.lower().replace("_", " ").replace("-", " ").split())
            if color in QLAB_COLORS:
                self.set(var, "color", color)
            elif color != "none":
                self.warn(
                    cue,
                    f"QLab has no color {cue.color!r}, so it was left out; QLab's colors are "
                    + ", ".join(QLAB_COLORS),
                )
        if not cue.armed:
            self.set(var, "armed", False)
        if cue.flagged:
            self.set(var, "flagged", True)
        if cue.pre_wait:
            self.set(var, "pre_wait", cue.pre_wait)
        if cue.post_wait:
            if cue.continue_mode is ContinueMode.AUTO_FOLLOW:
                self.warn(
                    cue,
                    "QLab can't wait after an auto-follow; the post wait was left out "
                    "(give the next cue a pre wait instead)",
                )
            else:
                self.set(var, "post_wait", cue.post_wait)
        if cue.continue_mode in _CONTINUE:
            self.set(var, "continue_mode", Enum(_CONTINUE[cue.continue_mode]))
        if cue.triggers:
            kinds = ", ".join(sorted({t.type for t in cue.triggers}))
            self.warn(cue, f"triggers ({kinds}) aren't exported to QLab yet; set them by hand")
        if cue.retrigger is not None:
            self.warn(cue, "retrigger isn't exported to QLab yet; set the second trigger by hand")

        if isinstance(cue, WaitCue):
            self.set(var, "duration", cue.duration)
        elif isinstance(cue, GroupCue):
            self.set(var, "mode", Enum(cue.mode.value))
        elif isinstance(cue, FadeCue):
            self.fade(cue, var)
        if isinstance(cue, MediaCue):
            self.media(cue, var)
        if isinstance(cue, PlaybackCue):
            self.playback(cue, var)
        if isinstance(cue, VisualCue):
            self.visual(cue, var)
        if isinstance(cue, VideoCue) and cue.hold_last_frame:
            self.set(var, "hold_at_end", True)
        if isinstance(cue, ImageCue) and cue.duration is not None:
            self.warn(cue, "an image's duration can't be set by script yet; QLab shows it until stopped")

    def media(self, cue: MediaCue, var: str) -> None:
        self.set(var, "file", MediaFile(self.show.media_path(cue)))
        if cue.fade_in or cue.fade_out:
            self.warn(cue, "QLab's fade-in/out lengths can't be set by script; set them by hand")

    def visual(self, cue: VisualCue, var: str) -> None:
        stage = self.show.video.stage_for(cue.stage)
        if stage is not None:
            self.set(var, "stage", _stage_name(stage))
        if cue.layer is not None:
            self.set(var, "layer", cue.layer)
        if cue.opacity != 100:
            self.set(var, "opacity", cue.opacity / 100)
        self.set(var, "fill_stage", cue.fit is not Fit.NONE)
        if cue.fit is not Fit.NONE:
            self.set(var, "fill_style", Enum(cue.fit.value))
        self.geometry(var, cue.position.x, cue.position.y, cue.scale.x, cue.scale.y, skip_defaults=True)
        if cue.rotation:
            self.warn(cue, "rotation can't be set on a QLab video cue by script yet; set it by hand")

    def geometry(self, var: str, x: float | None, y: float | None, sx: float | None, sy: float | None,
                 skip_defaults: bool = False) -> None:
        """Position and scale, converted to QLab's: y up instead of down."""
        if x is not None and not (skip_defaults and x == 0 and y == 0):
            self.set(var, "translation_x", x)
            self.set(var, "translation_y", -y if y else 0.0)
        if sx is not None and not (skip_defaults and sx == 1 and sy == 1):
            if sx != sy:
                self.set(var, "preserve_aspect_ratio", False)
            self.set(var, "scale_x", sx)
            self.set(var, "scale_y", sy)

    def playback(self, cue: PlaybackCue, var: str) -> None:
        if cue.start:
            self.set(var, "start_time", cue.start)
        if cue.end is not None:
            self.set(var, "end_time", cue.end)
        if cue.loop:
            self.set(var, "infinite_loop", True)
        elif cue.play_count > 1:
            self.set(var, "play_count", cue.play_count)
        if cue.rate != 1:
            self.set(var, "rate", cue.rate)
            self.set(var, "preserve_pitch", Enum("enabled" if cue.preserve_pitch else "disabled"))

        patch = self.patch_for(cue)
        if patch is not None and patch.name is not None:
            self.set(var, "patch", patch.name)
        if cue.level != 0:
            self.level(var, 0, 0, cue.level)
        if patch is None:
            return

        file_channels = self.channels_of(cue)
        for column, (output_id, channel) in enumerate(patch.columns, 1):
            send = cue.outputs.get(output_id)
            if send is None:
                self.level(var, 0, column, SILENT)
                continue
            self.level(var, 0, column, send.level if send.level is not None else 0.0)
            if file_channels is None:
                continue
            output = self.show.audio.output(output_id)
            sources = cue.matrix_for(output, file_channels).get(channel, {})
            for row in range(1, file_channels + 1):
                self.level(var, row, column, sources.get(row, SILENT))

    def fade(self, cue: FadeCue, var: str) -> None:
        self.set(var, "duration", cue.duration)
        if cue.stop_target_when_done:
            self.set(var, "stop_target_when_done", True)
        relative = cue.mode is FadeMode.RELATIVE
        if relative and cue.fades_sound:
            self.set(var, "audio_fade_mode", Enum("relative"))
        if relative and cue.fades_picture:
            self.set(var, "video_fade_mode", Enum("relative"))
        if cue.curve is not FadeCurve.S_CURVE:
            self.warn(cue, "the fade curve can't be set by script yet; QLab will use its default")
        if cue.rate is not None:
            self.warn(cue, "fading the rate isn't supported by the QLab exporter yet")
        self.fade_picture(cue, var)
        if cue.level is not None:
            self.level(var, 0, 0, cue.level)
        if not cue.outputs:
            return

        # A group's cues are assumed to share a patch; use the first one with sound.
        target = self.show.find(cue.target)
        if isinstance(target, PlaybackCue):
            audio = target
        elif isinstance(target, GroupCue):
            audio = next((c for c in iter_cues(target.cues) if isinstance(c, PlaybackCue)), None)
        else:
            audio = None
        patch = self.patch_for(audio) if audio is not None else None
        if patch is None:
            self.warn(cue, "output levels left out: the target plays through no known patch")
            return

        missing = []
        for output_id, send in cue.outputs.items():
            for channel in self.show.audio.output(output_id).channels:
                column = patch.column(output_id, channel)
                if column is None:
                    missing.append(_channel_label(self.show.audio, output_id, channel))
                    continue
                if send.level is not None:
                    self.level(var, 0, column, send.level)
                for row, db in (send.matrix or {}).get(channel, {}).items():
                    self.level(var, row, column, db)
        if missing:
            self.warn(cue, f"not on the target's patch, left out: {', '.join(missing)}")

    def fade_picture(self, cue: FadeCue, var: str) -> None:
        if cue.opacity is not None:
            self.set(var, "do_opacity", True)
            self.set(var, "opacity", cue.opacity / 100)
        if cue.position is not None:
            self.set(var, "do_translation", True)
            self.geometry(var, cue.position.x, cue.position.y, None, None)
        if cue.scale is not None:
            self.set(var, "do_scale", True)
            self.geometry(var, None, None, cue.scale.x, cue.scale.y)
        if cue.rotation is not None:
            self.set(var, "do_rotation", True)
            self.set(var, "rotation_type", 3)  # Z: rotation in the picture's plane
            self.set(var, "rotation", -cue.rotation)  # QLab counts counterclockwise

    # --- facts about cues with sound

    def patch_for(self, cue: PlaybackCue) -> QLabPatch | None:
        """The patch an audio cue plays through; None if it gives no outputs."""
        if cue.id in self._cue_patch:
            return self._cue_patch[cue.id]
        patch = None
        if cue.outputs and self.patches:
            needed = [
                (output_id, channel)
                for output_id in cue.outputs
                for channel in self.show.audio.output(output_id).channels
            ]
            patch = max(self.patches, key=lambda p: sum(1 for n in needed if n in p.columns))
            missing = [_channel_label(self.show.audio, *n) for n in needed if n not in patch.columns]
            if missing:
                self.warn(
                    cue,
                    f"a QLab cue plays through one patch; {', '.join(missing)} "
                    f"{'is' if len(missing) == 1 else 'are'} not on patch {patch.name!r} and will be silent",
                )
        self._cue_patch[cue.id] = patch
        return patch

    def channels_of(self, cue: PlaybackCue) -> int | None:
        if cue.id not in self._file_channels:
            channels = cue.file_channels
            if channels is None and self.base_dir is not None:
                channels = probe_channels(self.base_dir / self.show.media_path(cue))
            if channels is None:
                self.warn(
                    cue,
                    "can't tell how many channels the file has; set file_channels. "
                    "Crosspoints were left as QLab sets them.",
                )
            self._file_channels[cue.id] = channels
        return self._file_channels[cue.id]
