"""Export to QLC+ 4: a workspace (.qxw) and the fixture definitions (.qxf) it needs.

How the show maps onto QLC+:

- Each fixture is patched as a QLC+ fixture. A fixture type that is just
  ``intensity`` uses QLC+'s built-in Generic dimmer; every other type gets
  a fixture definition, manufacturer "cute", model the type's id, written
  as ``cute-<type>.qxf``. QLC+ looks for a definition it doesn't know in
  the workspace's folder under that name, so keep the files together.
- Each light cue becomes a Scene holding its full tracked look (every
  patched fixture, every channel), so a cue looks the same however it is
  reached.
- Each cue list with light cues becomes a Chaser of those scenes, one step
  per cue, with the fade times set per step, and a Cue List widget in the
  Virtual Console to run it. Tracking runs within a cue list.
- Step timing: fade in is the cue's ``up`` time (else ``duration``); a
  step's fade out is how the *next* cue fades levels down (QLC+ fades the
  outgoing step out as the next one fades in). A cue that waits for GO
  holds forever; auto-follow and auto-continue become the hold time.
- Raw ``dmx`` values on patched channels go into the fixture's values;
  values on unpatched addresses get a one-channel Generic dimmer each.
- Audio, video and image cues become Audio and Video functions, each with
  a button in the Virtual Console. They are not chaser steps: a chaser
  stops a step's function when it moves on, which would cut the sound.
- Other cues (memos, waits, groups, start/stop/fade cues) have no QLC+
  counterpart here and are left out; start/stop/pause/fade cues get a note.
"""

from __future__ import annotations

import io
import math
import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

from cute.export.notes import ExportNote
from cute.lighting import tracked_looks
from cute.model import (
    AudioCue,
    ContinueMode,
    FadeCue,
    Fit,
    GroupCue,
    GroupMode,
    MediaCue,
    PauseCue,
    PlaybackCue,
    Show,
    StartCue,
    StopCue,
    VisualCue,
)
from cute.model.cues import Cue, ScriptCue
from cute.model.lighting import FINE_SUFFIX, Fixture, LightCue, split_address

MANUFACTURER = "cute"
INFINITE = 4294967294
"""QLC+'s infinite time (Function::infiniteSpeed()): a step that holds until the next GO."""

GENERIC = "Generic"
"""QLC+'s built-in dimmer: manufacturer, model and mode."""

# Attribute -> QLC+ channel preset. A preset gives the channel its group,
# color and capabilities in QLC+.
PRESETS = {
    "intensity": "IntensityMasterDimmer",
    "red": "IntensityRed",
    "green": "IntensityGreen",
    "blue": "IntensityBlue",
    "white": "IntensityWhite",
    "amber": "IntensityAmber",
    "uv": "IntensityUV",
    "lime": "IntensityLime",
    "indigo": "IntensityIndigo",
    "cyan": "IntensityCyan",
    "cyan_led": "IntensityCyan",
    "magenta": "IntensityMagenta",
    "yellow": "IntensityYellow",
    "hue": "IntensityHue",
    "saturation": "IntensitySaturation",
    "pan": "PositionPan",
    "tilt": "PositionTilt",
    "zoom": "BeamZoomSmallBig",
    "focus": "BeamFocusNearFar",
    "iris": "ShutterIrisMinToMax",
    "strobe": "ShutterStrobeSlowFast",
    "color_wheel": "ColorWheel",
    "gobo": "GoboWheel",
    "gobo_index": "GoboIndex",
    "cto": "ColorCTOMixer",
}
FINE_PRESETS = {
    "intensity": "IntensityMasterDimmerFine",
    "red": "IntensityRedFine",
    "green": "IntensityGreenFine",
    "blue": "IntensityBlueFine",
    "white": "IntensityWhiteFine",
    "amber": "IntensityAmberFine",
    "uv": "IntensityUVFine",
    "lime": "IntensityLimeFine",
    "indigo": "IntensityIndigoFine",
    "cyan": "IntensityCyanFine",
    "magenta": "IntensityMagentaFine",
    "yellow": "IntensityYellowFine",
    "hue": "IntensityHueFine",
    "saturation": "IntensitySaturationFine",
    "pan": "PositionPanFine",
    "tilt": "PositionTiltFine",
    "zoom": "BeamZoomFine",
    "focus": "BeamFocusFine",
    "iris": "ShutterIrisFine",
    "color_wheel": "ColorWheelFine",
    "gobo": "GoboWheelFine",
    "gobo_index": "GoboIndexFine",
}
# Channels with no preset: the QLC+ group they go in, by name prefix.
GROUPS = (
    ("shutter", "Shutter"), ("prism", "Prism"), ("frost", "Beam"), ("edge", "Beam"),
    ("speed", "Speed"), ("pt_speed", "Speed"), ("color", "Colour"), ("gobo", "Gobo"),
    ("control", "Maintenance"), ("reset", "Maintenance"),
)

CUE_LIST_SIZE = (480, 320)
BUTTON_SIZE = (120, 60)
MARGIN = 10


@dataclass(frozen=True)
class QlcFile:
    name: str
    text: str


@dataclass
class QlcExport:
    """The workspace and fixture definitions, and what didn't carry over."""

    workspace: QlcFile
    definitions: list[QlcFile]
    notes: list[ExportNote]
    setup_sheet: list[str]
    cue_count: int
    """Light, audio, video and image cues exported."""

    @property
    def files(self) -> list[QlcFile]:
        return [self.workspace, *self.definitions]

    @property
    def warnings(self) -> list[str]:
        return [str(note) for note in self.notes]

    def zip(self) -> bytes:
        """Every file in one zip archive, to unpack into one folder."""
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for f in self.files:
                archive.writestr(f.name, f.text)
        return buffer.getvalue()


def to_qlc(show: Show, name: str = "show", media_prefix: str = "") -> QlcExport:
    """Export ``show`` as a QLC+ workspace named ``<name>.qxw``.

    ``media_prefix``: the show folder as seen from the folder the workspace
    will be in (a relative path, "" if they're the same folder). QLC+ reads
    media paths relative to the workspace.
    """
    return _Builder(show, name, media_prefix).build()


def file_stem(text: str) -> str:
    """A name that's safe as a file name."""
    return re.sub(r"[^\w .-]", "", text).strip() or "show"


def _ms(seconds: float) -> int:
    return int(round(seconds * 1000))


def _sub(parent: ET.Element, tag: str, text: object = None, **attrs: object) -> ET.Element:
    element = ET.SubElement(parent, tag, {k: str(v) for k, v in attrs.items()})
    if text is not None:
        element.text = str(text)
    return element


def _document(root: ET.Element, doctype: str) -> str:
    ET.indent(root, space=" ")
    body = ET.tostring(root, encoding="unicode")
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE {doctype}>\n{body}\n'


def _title(cue: Cue) -> str:
    """A function's name in QLC+: '12 Rain', 'Rain', '12', or the cue's type."""
    parts = [str(cue.number).strip(), cue.name.strip()]
    return " ".join(p for p in parts if p) or cue.label()


def _fixture_type_kind(channels: tuple[str, ...]) -> str:
    if "pan" in channels or "tilt" in channels:
        return "Moving Head"
    if any(PRESETS.get(c, "").startswith("Intensity") and c != "intensity" for c in channels):
        return "Color Changer"
    return "Dimmer"


def channel_name(attribute: str) -> str:
    """How QLC+ shows a channel: pan_fine -> 'Pan fine', uv -> 'UV'."""
    words = attribute.split("_")
    words[0] = words[0].upper() if words[0] in ("uv", "cto", "ctb", "rgb") else words[0].capitalize()
    return " ".join(words)


def fixture_definition(model: str, channels: tuple[str, ...]) -> QlcFile:
    """A QLC+ fixture definition with one mode holding ``channels`` in order."""
    root = ET.Element("FixtureDefinition", xmlns="http://www.qlcplus.org/FixtureDefinition")
    creator = _sub(root, "Creator")
    _sub(creator, "Name", "cute")
    _sub(creator, "Version", "1")
    _sub(creator, "Author", "cute")
    _sub(root, "Manufacturer", MANUFACTURER)
    _sub(root, "Model", model)
    _sub(root, "Type", _fixture_type_kind(channels))
    names = [channel_name(c) for c in channels]
    for channel, name in zip(channels, names):
        fine = channel.endswith(FINE_SUFFIX)
        base = channel.removesuffix(FINE_SUFFIX)
        preset = (FINE_PRESETS if fine else PRESETS).get(base)
        if preset:
            _sub(root, "Channel", Name=name, Preset=preset)
            continue
        element = _sub(root, "Channel", Name=name)
        group = next((g for prefix, g in GROUPS if base.startswith(prefix)), "Effect")
        _sub(element, "Group", group, Byte=1 if fine else 0)
        _sub(element, "Capability", name, Min=0, Max=255)
    mode = _sub(root, "Mode", Name=f"{len(channels)} channel")
    for i, name in enumerate(names):
        _sub(mode, "Channel", name, Number=i)
    file_name = f"{MANUFACTURER}-{model}.qxf".replace(" ", "-")
    return QlcFile(file_name, _document(root, "FixtureDefinition"))


@dataclass
class _Patched:
    """A QLC+ fixture: a rig fixture or a stand-in for raw DMX."""

    id: int
    name: str
    universe: int  # 1-based, as in the show
    address: int  # 1-based
    channels: int
    model: str | None  # None: the Generic dimmer
    fixture: Fixture | None = None

    def slots(self) -> list[tuple[int, int]]:
        return [(self.universe, self.address + i) for i in range(self.channels)]


@dataclass
class _Builder:
    show: Show
    name: str
    media_prefix: str
    notes: list[ExportNote] = field(default_factory=list)
    patched: list[_Patched] = field(default_factory=list)
    definitions: dict[str, QlcFile] = field(default_factory=dict)
    next_function: int = 0

    def warn(self, cue: Cue | None, message: str) -> None:
        if cue is None:
            self.notes.append(ExportNote(message))
        else:
            self.notes.append(ExportNote(message, cue.id, cue.label()))

    def function_id(self) -> int:
        self.next_function += 1
        return self.next_function - 1

    # --- the whole show

    def build(self) -> QlcExport:
        root = ET.Element("Workspace", xmlns="http://www.qlcplus.org/Workspace", CurrentWindow="VirtualConsole")
        creator = _sub(root, "Creator")
        _sub(creator, "Name", "cute")
        _sub(creator, "Version", "1")
        _sub(creator, "Author", "cute")
        engine = _sub(root, "Engine")

        self.patch()
        io_map = _sub(engine, "InputOutputMap")
        universes = max([4, *(p.universe for p in self.patched)])
        for u in range(universes):
            _sub(io_map, "Universe", Name=f"Universe {u + 1}", ID=u)
        for p in self.patched:
            self.fixture_xml(engine, p)

        cue_lists: list[tuple[str, int]] = []  # (caption, chaser id)
        buttons: list[tuple[str, int]] = []  # (caption, function id)
        exported = 0
        for cue_list in self.show.cue_lists:
            steps = self.light_steps(engine, cue_list.cues)
            exported += len(steps)
            if steps:
                caption = cue_list.name or cue_list.id
                cue_lists.append((caption, self.chaser(engine, caption, steps)))
            for cue in cue_list.walk():
                if isinstance(cue, MediaCue):
                    exported += 1
                    buttons.append((_title(cue), self.media(engine, cue)))
                elif isinstance(cue, (StartCue, StopCue, PauseCue, FadeCue, ScriptCue)):
                    self.warn(cue, f"{cue.type} cues aren't exported to QLC+; it was left out")
                if cue.triggers:
                    kinds = ", ".join(sorted({t.type for t in cue.triggers}))
                    self.warn(cue, f"triggers ({kinds}) aren't exported to QLC+ yet; set them by hand")
            if cue_list.timecode is not None:
                self.warn(None, f"cue list {cue_list.name or cue_list.id!r}: timecode isn't exported to QLC+")

        self.virtual_console(root, cue_lists, buttons)
        workspace = QlcFile(f"{file_stem(self.name)}.qxw", _document(root, "Workspace"))
        return QlcExport(
            workspace=workspace,
            definitions=list(self.definitions.values()),
            notes=self.notes,
            setup_sheet=self.setup_sheet(workspace, bool(cue_lists), bool(buttons)),
            cue_count=exported,
        )

    def setup_sheet(self, workspace: QlcFile, has_lists: bool, has_media: bool) -> list[str]:
        lines: list[str] = []
        if self.definitions:
            names = ", ".join(self.definitions)
            lines.append(f"Keep {workspace.name} in the same folder as its fixture definitions ({names}).")
        used = sorted({p.universe for p in self.patched})
        if used:
            lines.append(
                "Patch an output for universe(s) " + ", ".join(map(str, used))
                + " in QLC+'s Inputs/Outputs tab (e.g. DMX USB, Art-Net or sACN)."
            )
        if has_lists:
            lines.append("Run the show from the Virtual Console: each cue list is a Cue List widget (GO is its Next button).")
        if has_media:
            lines.append(
                "Audio and video cues are buttons in the Virtual Console; they don't run from the cue list. "
                "Media paths are relative to the workspace's folder."
            )
        return lines

    # --- the patch

    def patch(self) -> None:
        rig = self.show.rig
        taken: set[tuple[int, int]] = set()
        for fixture in rig.fixtures:
            if fixture.address is None:
                self.notes.append(ExportNote(f"fixture {fixture.id!r} isn't patched, so it isn't in the QLC+ workspace"))
                continue
            channels = rig.channels(fixture)
            universe, address = split_address(fixture.address)
            model = None if channels == ("intensity",) else fixture.type
            if model is not None and model not in self.definitions:
                self.definitions[model] = fixture_definition(model, channels)
            p = _Patched(len(self.patched), fixture.name or fixture.id, universe, address, len(channels), model, fixture)
            self.patched.append(p)
            taken.update(p.slots())
        raw = sorted(
            {split_address(a) for c in self.show.walk() if isinstance(c, LightCue) for a in c.dmx} - taken
        )
        for universe, address in raw:
            self.patched.append(_Patched(len(self.patched), f"DMX {universe}/{address}", universe, address, 1, None))

    def fixture_xml(self, engine: ET.Element, p: _Patched) -> None:
        element = _sub(engine, "Fixture")
        if p.model is None:
            _sub(element, "Manufacturer", GENERIC)
            _sub(element, "Model", GENERIC)
            _sub(element, "Mode", GENERIC)
        else:
            _sub(element, "Manufacturer", MANUFACTURER)
            _sub(element, "Model", p.model)
            _sub(element, "Mode", f"{p.channels} channel")
        _sub(element, "ID", p.id)
        _sub(element, "Name", p.name)
        _sub(element, "Universe", p.universe - 1)
        _sub(element, "Address", p.address - 1)
        _sub(element, "Channels", p.channels)

    # --- light cues

    def light_steps(self, engine: ET.Element, cues: list[Cue]) -> list[tuple[LightCue, int]]:
        """A scene per light cue in ``cues``; (cue, scene id) in order."""
        for cue in _in_timeline_groups(cues):
            self.warn(cue, "a light cue inside a timeline group is its own step in QLC+'s cue list")
        steps: list[tuple[LightCue, int]] = []
        for look in tracked_looks(self.show.rig, cues):
            cue = look.cue
            if not cue.armed:
                self.warn(cue, "QLC+ steps can't be disarmed; it was exported armed")
            if cue.pre_wait:
                self.warn(cue, "QLC+ steps have no pre wait; it was left out")
            values = look.values(self.show.rig)
            scene_id = self.function_id()
            scene = _sub(engine, "Function", ID=scene_id, Type="Scene", Name=_title(cue))
            _sub(scene, "Speed", FadeIn=_ms(_up(cue)), FadeOut=_ms(_down(cue)), Duration=0)
            for p in self.patched:
                pairs = [f"{i},{values.get(slot, 0)}" for i, slot in enumerate(p.slots())]
                _sub(scene, "FixtureVal", ",".join(pairs), ID=p.id)
            steps.append((cue, scene_id))
        return steps

    def chaser(self, engine: ET.Element, caption: str, steps: list[tuple[LightCue, int]]) -> int:
        chaser_id = self.function_id()
        chaser = _sub(engine, "Function", ID=chaser_id, Type="Chaser", Name=caption)
        _sub(chaser, "Speed", FadeIn=0, FadeOut=0, Duration=0)
        _sub(chaser, "Direction", "Forward")
        _sub(chaser, "RunOrder", "SingleShot")
        _sub(chaser, "SpeedModes", FadeIn="PerStep", FadeOut="PerStep", Duration="PerStep")
        for i, (cue, scene_id) in enumerate(steps):
            following = steps[i + 1][0] if i + 1 < len(steps) else cue
            fade_in = _ms(_up(cue))
            hold = self.hold(cue)
            duration = INFINITE if hold == INFINITE else fade_in + hold
            _sub(
                chaser, "Step", scene_id,
                Number=i, FadeIn=fade_in, Hold=hold, FadeOut=_ms(_down(following)),
                Duration=duration, Note=cue.label(),
            )
        return chaser_id

    def hold(self, cue: LightCue) -> int:
        """How long the step holds after fading in before the chaser moves on (ms)."""
        if cue.continue_mode is ContinueMode.AUTO_FOLLOW:
            # Next cue starts post_wait after this one ends (when its slower fade finishes).
            return _ms(max(_up(cue), _down(cue)) - _up(cue) + cue.post_wait)
        if cue.continue_mode is ContinueMode.AUTO_CONTINUE:
            # Next cue starts post_wait after this one starts.
            hold = _ms(cue.post_wait - _up(cue))
            if hold < 0:
                self.warn(
                    cue,
                    "QLC+ can't start the next step before this one has faded in; "
                    f"it continues after {_up(cue):g}s instead of {cue.post_wait:g}s",
                )
                return 0
            return hold
        return INFINITE

    # --- audio and video

    def media(self, engine: ET.Element, cue: MediaCue) -> int:
        function_id = self.function_id()
        kind = "Audio" if isinstance(cue, AudioCue) else "Video"
        element = _sub(engine, "Function", ID=function_id, Type=kind, Name=_title(cue))
        _sub(element, "Speed", FadeIn=_ms(cue.fade_in), FadeOut=_ms(cue.fade_out), Duration=0)
        loop = isinstance(cue, PlaybackCue) and cue.loop
        _sub(element, "RunOrder", "Loop" if loop else "SingleShot")
        path = posixpath.normpath(posixpath.join(self.media_prefix, self.show.media_path(cue)))
        attrs: dict[str, object] = {}
        if isinstance(cue, PlaybackCue):
            if cue.level != 0 and kind == "Audio":
                attrs["Volume"] = f"{10 ** (cue.level / 20):.4g}" if cue.level > -math.inf else "0"
            if cue.start or cue.end is not None:
                self.warn(cue, "QLC+ plays the whole file; start and end times were left out")
            if cue.rate != 1:
                self.warn(cue, "QLC+ can't change the playback rate; it was left out")
            if not cue.loop and cue.play_count > 1:
                self.warn(cue, "QLC+ plays once or loops; the play count was left out")
            if cue.outputs:
                self.warn(cue, "QLC+ plays through one audio device; output routing was left out")
        if isinstance(cue, VisualCue):
            if cue.fit is not Fit.NONE:
                attrs["Fullscreen"] = 1
            if cue.layer is not None or cue.opacity != 100:
                self.warn(cue, "QLC+ video has no layers or opacity; they were left out")
        _sub(element, "Source", path, **attrs)
        return function_id

    # --- the virtual console

    def virtual_console(self, root: ET.Element, cue_lists: list[tuple[str, int]], buttons: list[tuple[str, int]]) -> None:
        vc = _sub(root, "VirtualConsole")
        frame = _sub(vc, "Frame", Caption="")
        widget_id = 0
        x = MARGIN
        for caption, chaser_id in cue_lists:
            widget = _sub(frame, "CueList", Caption=caption, ID=widget_id)
            widget_id += 1
            _window(widget, x, MARGIN, *CUE_LIST_SIZE)
            _appearance(widget)
            _sub(widget, "Chaser", chaser_id)
            x += CUE_LIST_SIZE[0] + MARGIN
        top = MARGIN + (CUE_LIST_SIZE[1] + MARGIN if cue_lists else 0)
        per_row = 8
        for i, (caption, function_id) in enumerate(buttons):
            widget = _sub(frame, "Button", Caption=caption, ID=widget_id, Icon="")
            widget_id += 1
            col, row = i % per_row, i // per_row
            _window(widget, MARGIN + col * (BUTTON_SIZE[0] + MARGIN), top + row * (BUTTON_SIZE[1] + MARGIN), *BUTTON_SIZE)
            _appearance(widget)
            _sub(widget, "Function", ID=function_id)
            _sub(widget, "Action", "Toggle")
        properties = _sub(vc, "Properties")
        _sub(properties, "Size", Width=1920, Height=1080)
        _sub(properties, "GrandMaster", ChannelMode="Intensity", ValueMode="Reduce")


def _window(widget: ET.Element, x: int, y: int, width: int, height: int) -> None:
    _sub(widget, "WindowState", Visible="True", X=x, Y=y, Width=width, Height=height)


def _appearance(widget: ET.Element) -> None:
    appearance = _sub(widget, "Appearance")
    _sub(appearance, "FrameStyle", "None")
    _sub(appearance, "ForegroundColor", "Default")
    _sub(appearance, "BackgroundColor", "Default")
    _sub(appearance, "BackgroundImage", "None")
    _sub(appearance, "Font", "Default")


def _up(cue: LightCue) -> float:
    return cue.up if cue.up is not None else cue.duration


def _down(cue: LightCue) -> float:
    return cue.down if cue.down is not None else cue.duration


def _in_timeline_groups(cues: list[Cue], inside: bool = False) -> list[LightCue]:
    found: list[LightCue] = []
    for cue in cues:
        if isinstance(cue, LightCue) and inside:
            found.append(cue)
        elif isinstance(cue, GroupCue):
            found += _in_timeline_groups(cue.cues, inside or cue.mode is GroupMode.TIMELINE)
    return found


__all__ = ["QlcExport", "QlcFile", "file_stem", "fixture_definition", "to_qlc"]
