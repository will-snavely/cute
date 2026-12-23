"""What the lights do: each light cue's tracked state, and the DMX values for a state.

A *state* maps fixture id -> attribute -> value (0-100). Light cues track:
each one starts from the state the cue before it left and changes only
what it names. Exporters for cue-only systems (QLC+ scenes, for one) use
the full tracked state of each cue.

Turning a state into DMX:

- Unset attributes sit at home: pan and tilt 50, red/green/blue 100 (so a
  fixture with an intensity channel shows white), everything else 0.
  Intensity is 0 until a cue sets it.
- A fixture with no intensity channel but color channels gets a virtual
  intensity, which scales its color channels.
- ``<attribute>_fine`` channels carry the low byte of a 16-bit value.
- Raw ``dmx`` values go on top. They track too.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from cute.model.cues import Cue, iter_cues
from cute.model.lighting import CMY_CHANNELS, COLOR_CHANNELS, FINE_SUFFIX, Fixture, LightCue, Rig, split_address

State = dict[str, dict[str, float]]
"""Fixture id -> attribute -> value 0-100."""

HOME = {"pan": 50.0, "tilt": 50.0, "red": 100.0, "green": 100.0, "blue": 100.0}
"""Where unset attributes sit. Anything not listed sits at 0."""

DIMMED = ("red", "green", "blue", "white", "amber", "uv", "lime", "cyan_led")
"""Channels a virtual intensity scales."""


def parse_color(hex: str) -> tuple[float, float, float]:
    """#rrggbb -> red, green, blue as 0-100."""
    return tuple(int(hex[i : i + 2], 16) / 2.55 for i in (1, 3, 5))  # type: ignore[return-value]


def _expand(rig: Rig, fixture: Fixture, value: float | dict[str, float | str]) -> dict[str, float]:
    """A level value as attribute values for this fixture (color becomes RGB or CMY)."""
    if not isinstance(value, dict):
        return {"intensity": float(value)}
    out: dict[str, float] = {}
    channels = rig.channels(fixture)
    for attribute, v in value.items():
        if attribute == "color" and isinstance(v, str):
            rgb = parse_color(v)
            if all(c in channels for c in CMY_CHANNELS) and not all(c in channels for c in COLOR_CHANNELS):
                out.update({c: 100 - x for c, x in zip(CMY_CHANNELS, rgb)})
            else:
                out.update(dict(zip(COLOR_CHANNELS, rgb)))
        elif not isinstance(v, str):
            out[attribute] = float(v)
    return out


def cue_changes(rig: Rig, cue: LightCue) -> State:
    """What one light cue sets. Group levels apply first, then fixture levels."""
    changes: State = {}
    ordered = sorted(cue.levels.items(), key=lambda item: rig.fixture(item[0]) is not None)
    for target, value in ordered:
        for fixture in rig.resolve(target):
            changes.setdefault(fixture.id, {}).update(_expand(rig, fixture, value))
    return changes


@dataclass(frozen=True)
class Look:
    """A light cue and the full state after it: tracked levels and raw DMX values."""

    cue: LightCue
    state: State
    dmx: dict[str, int]

    def values(self, rig: Rig) -> dict[tuple[int, int], int]:
        return dmx_values(rig, self.state, self.dmx)


def tracked_looks(rig: Rig, cues: Iterable[Cue]) -> list[Look]:
    """Each light cue in ``cues`` (groups included, in order) with the full state after it."""
    state: State = {}
    raw: dict[str, int] = {}
    result: list[Look] = []
    for cue in iter_cues(cues):
        if not isinstance(cue, LightCue):
            continue
        state = {fid: dict(attrs) for fid, attrs in state.items()}
        for fid, attrs in cue_changes(rig, cue).items():
            state.setdefault(fid, {}).update(attrs)
        raw = raw | cue.dmx
        result.append(Look(cue, state, raw))
    return result


def supports(rig: Rig, fixture: Fixture, attribute: str) -> bool:
    """Whether setting this attribute on this fixture does anything."""
    channels = rig.channels(fixture)
    if attribute in channels:
        return True
    if attribute == "intensity":
        return any(c in channels for c in DIMMED)
    if attribute == "color":
        return all(c in channels for c in COLOR_CHANNELS) or all(c in channels for c in CMY_CHANNELS)
    return False


def unsupported(rig: Rig, cue: LightCue) -> list[tuple[str, str]]:
    """(target, attribute) pairs in the cue that none of the target's fixtures can do."""
    found: list[tuple[str, str]] = []
    for target, value in cue.levels.items():
        fixtures = rig.resolve(target)
        if not fixtures:
            continue
        attributes = ["intensity"] if not isinstance(value, dict) else list(value)
        for attribute in attributes:
            if not any(supports(rig, f, attribute) for f in fixtures):
                found.append((target, attribute))
    return found


def _scale(value: float, top: int) -> int:
    """0-100 -> 0-top, rounding halves up (so 50% is 128 of 255)."""
    return max(0, min(top, int(value * top / 100 + 0.5)))


def fixture_dmx(rig: Rig, fixture: Fixture, attributes: dict[str, float]) -> list[int]:
    """The fixture's channel values (0-255) in DMX order."""
    channels = rig.channels(fixture)
    values = {c: attributes.get(c, HOME.get(c, 0.0)) for c in channels if not c.endswith(FINE_SUFFIX)}
    if "intensity" not in channels:
        level = attributes.get("intensity", 0.0) / 100
        for c in DIMMED:
            if c in values:
                values[c] *= level
    out: list[int] = []
    for c in channels:
        if c.endswith(FINE_SUFFIX):
            out.append(_scale(values.get(c.removesuffix(FINE_SUFFIX), 0.0), 65535) & 0xFF)
        elif f"{c}{FINE_SUFFIX}" in channels:
            out.append(_scale(values[c], 65535) >> 8)
        else:
            out.append(_scale(values[c], 255))
    return out


def dmx_values(rig: Rig, state: State, raw: dict[str, int] | None = None) -> dict[tuple[int, int], int]:
    """(universe, address) -> 0-255 for every patched fixture, then the raw values on top."""
    out: dict[tuple[int, int], int] = {}
    for fixture in rig.fixtures:
        slots = rig.footprint(fixture)
        if slots:
            out.update(zip(slots, fixture_dmx(rig, fixture, state.get(fixture.id, {}))))
    for address, value in (raw or {}).items():
        out[split_address(address)] = value
    return out
