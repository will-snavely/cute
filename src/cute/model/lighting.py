"""Lighting: the rig (fixture types, fixtures, groups, DMX patch) and light cues.

The rig says what lights there are and where they're patched. A light cue
sets levels on fixtures or groups, as an intensity (``front: 80``) or as
attributes (``mover-1: {intensity: 100, pan: 30, color: "#ff8800"}``),
plus raw DMX values as an escape hatch. Cues track: a light cue changes
only what it names, and everything else stays as the cues before it left
it (see ``cute.lighting``).

Attribute values are 0-100, including pan and tilt (percent of the
fixture's range). ``color`` is a #rrggbb that sets a fixture's red, green
and blue (or cyan, magenta and yellow) channels.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, ClassVar, Literal

from pydantic import BeforeValidator, Field, PositiveInt, WithJsonSchema, model_validator

from cute.model.base import CueBase, CuteModel
from cute.units import Duration, Percent

DMX_CHANNELS = 512

Name = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+$")]
"""A fixture, group or fixture type id: letters, digits, '_' and '-'."""

Attribute = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
"""An attribute (channel function) name, e.g. intensity, red, pan, pan_fine."""

COLOR_CHANNELS = ("red", "green", "blue")
CMY_CHANNELS = ("cyan", "magenta", "yellow")
FINE_SUFFIX = "_fine"

BUILTIN_TYPES: dict[str, tuple[str, ...]] = {
    "dimmer": ("intensity",),
    "rgb": ("red", "green", "blue"),
    "rgbw": ("red", "green", "blue", "white"),
    "rgba": ("red", "green", "blue", "amber"),
    "drgb": ("intensity", "red", "green", "blue"),
    "drgbw": ("intensity", "red", "green", "blue", "white"),
}
"""Fixture types every rig has, with their channels in DMX order."""


# --- DMX addresses -------------------------------------------------------------

_ADDRESS = re.compile(r"^\s*(?:(\d+)\s*[/.]\s*)?(\d+)\s*$")


def parse_address(value: Any) -> Any:
    """Read a DMX address as "universe/address": "2/101", "101" or 101 (universe 1)."""
    if isinstance(value, bool):
        raise ValueError("expected a DMX address, got a boolean")
    if isinstance(value, int):
        value = str(value)
    if isinstance(value, str):
        m = _ADDRESS.match(value)
        if not m:
            raise ValueError(f"cannot read {value!r} as a DMX address; use universe/address, e.g. \"1/101\"")
        universe, address = int(m.group(1) or 1), int(m.group(2))
        if universe < 1:
            raise ValueError(f"{value!r}: universes start at 1")
        if not 1 <= address <= DMX_CHANNELS:
            raise ValueError(f"{value!r}: a DMX address is 1-{DMX_CHANNELS}")
        return f"{universe}/{address}"
    return value


DmxAddress = Annotated[
    str,
    BeforeValidator(parse_address),
    WithJsonSchema(
        {
            "type": ["string", "integer"],
            "description": "Universe/address, e.g. \"1/101\"; a plain number is in universe 1.",
        }
    ),
]
"""A DMX address, stored as "universe/address"."""


def split_address(address: str) -> tuple[int, int]:
    universe, _, channel = address.partition("/")
    return int(universe), int(channel)


# --- The rig ---------------------------------------------------------------


class FixtureType(CuteModel):
    """A kind of fixture: its channels in DMX order.

    Name channels by attribute: intensity, red, green, blue, white, amber,
    uv, cyan, magenta, yellow, pan, tilt, zoom, focus, iris, strobe, ...
    A channel named ``<attribute>_fine`` is the low byte of a 16-bit
    attribute. Unknown names are allowed and set like any other.
    """

    dump_first: ClassVar[tuple[str, ...]] = ("id",)

    id: Name
    name: str = ""
    channels: list[Attribute] = Field(min_length=1)

    @model_validator(mode="after")
    def check_channels(self) -> FixtureType:
        dups = sorted({c for c in self.channels if self.channels.count(c) > 1})
        if dups:
            raise ValueError(f"fixture type {self.id!r} lists channel(s) {', '.join(dups)} twice")
        for channel in self.channels:
            if channel.endswith(FINE_SUFFIX) and channel.removesuffix(FINE_SUFFIX) not in self.channels:
                raise ValueError(
                    f"fixture type {self.id!r} has {channel} without {channel.removesuffix(FINE_SUFFIX)}"
                )
        return self


class Fixture(CuteModel):
    """One light: its type and where it's patched."""

    dump_first: ClassVar[tuple[str, ...]] = ("id",)

    id: Name
    name: str = ""
    type: Name = Field("dimmer", description="A built-in type (" + ", ".join(BUILTIN_TYPES) + ") or one of fixture_types.")
    address: DmxAddress | None = Field(None, description="First DMX channel. Unpatched if omitted.")
    channel: PositiveInt | None = Field(None, description="The console channel number, if the console uses one.")


class FixtureGroup(CuteModel):
    """Fixtures set together, e.g. a front wash."""

    dump_first: ClassVar[tuple[str, ...]] = ("id",)

    id: Name
    name: str = ""
    fixtures: list[Name] = Field(default_factory=list)


class Rig(CuteModel):
    """The show's lights: fixture types, fixtures with their patch, and groups."""

    fixture_types: list[FixtureType] = Field(
        default_factory=list, description="Types beyond the built-in ones: " + ", ".join(BUILTIN_TYPES) + "."
    )
    fixtures: list[Fixture] = Field(default_factory=list)
    groups: list[FixtureGroup] = Field(default_factory=list)

    def fixture(self, id: str) -> Fixture | None:
        return next((f for f in self.fixtures if f.id == id), None)

    def group(self, id: str) -> FixtureGroup | None:
        return next((g for g in self.groups if g.id == id), None)

    def channels(self, fixture: Fixture) -> tuple[str, ...]:
        """The fixture's channels in DMX order (empty if its type is unknown)."""
        if fixture.type in BUILTIN_TYPES:
            return BUILTIN_TYPES[fixture.type]
        custom = next((t for t in self.fixture_types if t.id == fixture.type), None)
        return tuple(custom.channels) if custom else ()

    def resolve(self, target: str) -> list[Fixture]:
        """The fixtures a fixture or group id names (empty if neither)."""
        if (fixture := self.fixture(target)) is not None:
            return [fixture]
        if (group := self.group(target)) is not None:
            return [f for id in group.fixtures if (f := self.fixture(id)) is not None]
        return []

    def footprint(self, fixture: Fixture) -> list[tuple[int, int]]:
        """The (universe, address) pairs the fixture occupies."""
        if fixture.address is None:
            return []
        universe, start = split_address(fixture.address)
        return [(universe, start + i) for i in range(len(self.channels(fixture)))]

    @model_validator(mode="after")
    def check_rig(self) -> Rig:
        problems: list[str] = []
        type_ids = [t.id for t in self.fixture_types]
        for dup in sorted({i for i in type_ids if type_ids.count(i) > 1}):
            problems.append(f"duplicate fixture type id {dup!r}")
        for builtin in sorted(set(type_ids) & set(BUILTIN_TYPES)):
            problems.append(f"fixture type {builtin!r} is built in; give yours another id")
        ids = [f.id for f in self.fixtures] + [g.id for g in self.groups]
        for dup in sorted({i for i in ids if ids.count(i) > 1}):
            problems.append(f"fixtures and groups share the id {dup!r}; each needs its own")
        known_types = set(type_ids) | set(BUILTIN_TYPES)
        for fixture in self.fixtures:
            if fixture.type not in known_types:
                problems.append(f"fixture {fixture.id!r} has unknown type {fixture.type!r}")
        for group in self.groups:
            for id in group.fixtures:
                if self.fixture(id) is None:
                    problems.append(f"group {group.id!r} lists unknown fixture {id!r}")
        channels: dict[int, str] = {}
        for fixture in self.fixtures:
            if fixture.channel is None:
                continue
            if fixture.channel in channels:
                problems.append(
                    f"fixtures {channels[fixture.channel]!r} and {fixture.id!r} both use console channel {fixture.channel}"
                )
            channels.setdefault(fixture.channel, fixture.id)
        used: dict[tuple[int, int], str] = {}
        for fixture in self.fixtures:
            footprint = self.footprint(fixture)
            if footprint and footprint[-1][1] > DMX_CHANNELS:
                problems.append(
                    f"fixture {fixture.id!r} at {fixture.address} needs {len(footprint)} channels "
                    f"and runs past {DMX_CHANNELS}"
                )
            clash = next((used[slot] for slot in footprint if slot in used), None)
            if clash is not None:
                problems.append(f"fixtures {clash!r} and {fixture.id!r} overlap in the DMX patch")
            for slot in footprint:
                used.setdefault(slot, fixture.id)
        if problems:
            raise ValueError("; ".join(problems))
        return self


# --- Light cues ------------------------------------------------------------

HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")

Attributes = dict[Attribute, Annotated[Percent | str, Field(union_mode="left_to_right")]]
"""Attribute values: numbers 0-100, and ``color`` as #rrggbb."""

LevelValue = Annotated[
    Percent | Attributes,
    WithJsonSchema(
        {
            "anyOf": [
                {"type": "number", "minimum": 0, "maximum": 100},
                {"type": "string"},
                {"type": "object", "additionalProperties": {"type": ["number", "string"]}},
            ],
            "description": "An intensity (0-100), or attributes: {intensity: 80, color: \"#ff8800\", pan: 30}.",
        }
    ),
]


class LightCue(CueBase):
    """Sets lighting levels on fixtures and groups, fading to them.

    Cues track: only the fixtures and attributes named here change. Group
    levels apply first, then fixture levels, so a fixture's own entry wins.
    """

    type: Literal["light"] = "light"
    levels: dict[Name, LevelValue] = Field(
        default_factory=dict,
        description="Fixture or group id -> an intensity (0-100) or attributes "
        "({intensity: 80, color: \"#ff8800\", pan: 30}).",
    )
    dmx: dict[DmxAddress, Annotated[int, Field(ge=0, le=255)]] = Field(
        default_factory=dict, description="Raw DMX values (0-255) by address, applied after levels."
    )
    duration: Duration = Field(3.0, description="Fade time.")
    up: Duration | None = Field(None, description="Fade time for levels that rise, if not duration.")
    down: Duration | None = Field(None, description="Fade time for levels that fall, if not duration.")

    @model_validator(mode="after")
    def check_levels(self) -> LightCue:
        for target, value in self.levels.items():
            if not isinstance(value, dict):
                continue
            for attribute, v in value.items():
                if attribute == "color":
                    if not (isinstance(v, str) and HEX_COLOR.match(v)):
                        raise ValueError(f"levels.{target}.color: expected #rrggbb, got {v!r}")
                elif isinstance(v, str):
                    raise ValueError(f"levels.{target}.{attribute}: expected a number 0-100, got {v!r}")
        return self
