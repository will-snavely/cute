"""Audio: logical outputs, physical devices, and the audio cue.

Routing has three layers:

    file channels --(cue's matrix)--> logical outputs --(device routes)--> device channels

Logical outputs ("mains", "sub", "foh-delay") are part of the show's design.
Devices say where those outputs physically go in a given venue, so moving
the show changes only the devices.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Any, ClassVar, Literal

from pydantic import (
    BeforeValidator,
    Field,
    PositiveInt,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)

from cutey.model.base import CuteyModel
from cutey.model.media import MediaCue
from cutey.units import Duration, Level

Name = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+$")]
"""An output or channel name: letters, digits, '_' and '-' (no dots)."""

MONO_SUM_DB = -3.0
"""Level of each file channel when several are summed into a one-channel output."""


# --- Outputs and devices -----------------------------------------------------


def _channels_from_count(value: Any) -> Any:
    if isinstance(value, int) and not isinstance(value, bool):
        if value < 1:
            raise ValueError("an output needs at least one channel")
        return [str(i) for i in range(1, value + 1)]
    return value


class AudioOutput(CuteyModel):
    """A logical output, e.g. 'mains' with channels L and R.

    Refer to one channel as 'output.channel' ('mains.L'); a one-channel
    output can be referred to by its id alone.
    """

    dump_first: ClassVar[tuple[str, ...]] = ("id",)

    id: Name
    name: str = ""
    channels: Annotated[list[Name], BeforeValidator(_channels_from_count)] = Field(
        default_factory=lambda: ["1"],
        description="Channel names, or a channel count (2 means channels '1' and '2').",
    )

    @field_validator("channels")
    @classmethod
    def check_channels(cls, channels: list[str]) -> list[str]:
        if not channels:
            raise ValueError("an output needs at least one channel")
        if len(set(channels)) != len(channels):
            raise ValueError("channel names must be unique")
        return channels


DeviceChannels = PositiveInt | list[PositiveInt]


class AudioDevice(CuteyModel):
    """A physical audio device and which of its channels each output feeds.

    ``routes`` maps an output or output channel to device channels (from 1):

        mains: [1, 2]     # mains.L -> 1, mains.R -> 2 (one per channel)
        sub: 3            # one-channel output -> 3
        sub: [3, 4]       # one-channel output -> 3 and 4
        mains.L: [1, 5]   # one channel -> 1 and 5
    """

    dump_first: ClassVar[tuple[str, ...]] = ("id",)

    id: Name
    name: str = Field("", description="The device's name as the computer shows it.")
    routes: dict[str, DeviceChannels] = Field(default_factory=dict)


class AudioSetup(CuteyModel):
    """The show's audio outputs, and the devices that carry them."""

    outputs: list[AudioOutput] = Field(default_factory=list)
    devices: list[AudioDevice] = Field(default_factory=list)

    def output(self, id: str) -> AudioOutput | None:
        return next((o for o in self.outputs if o.id == id), None)

    def resolve(self, ref: str) -> tuple[AudioOutput, list[str]]:
        """The output and channel names an 'output' or 'output.channel' ref names."""
        output_id, dot, channel = ref.partition(".")
        output = self.output(output_id)
        if output is None:
            raise KeyError(f"unknown audio output {output_id!r}")
        if not dot:
            return output, list(output.channels)
        if channel not in output.channels:
            raise KeyError(f"audio output {output_id!r} has no channel {channel!r}")
        return output, [channel]

    def device_routes(self, device: AudioDevice) -> dict[tuple[str, str], list[int]]:
        """(output id, channel) -> device channels, for every route of a device."""
        result: dict[tuple[str, str], list[int]] = {}
        for ref, dest in device.routes.items():
            output, channels = self.resolve(ref)
            dests = [dest] if isinstance(dest, int) else dest
            if len(channels) == 1:
                pairs = [(channels[0], d) for d in dests]
            else:
                pairs = list(zip(channels, dests, strict=True))
            for channel, d in pairs:
                result.setdefault((output.id, channel), []).append(d)
        return result

    @model_validator(mode="after")
    def check_setup(self) -> AudioSetup:
        problems: list[str] = []
        for kind, items in (("output", self.outputs), ("device", self.devices)):
            ids = [item.id for item in items]
            for dup in sorted({i for i in ids if ids.count(i) > 1}):
                problems.append(f"duplicate audio {kind} id {dup!r}")
        for device in self.devices:
            for ref, dest in device.routes.items():
                try:
                    _, channels = self.resolve(ref)
                except KeyError as e:
                    problems.append(f"device {device.id!r}: {e.args[0]}")
                    continue
                if len(channels) > 1 and (isinstance(dest, int) or len(dest) != len(channels)):
                    problems.append(
                        f"device {device.id!r}: route {ref!r} needs one device channel "
                        f"for each of its {len(channels)} channels"
                    )
        if problems:
            raise ValueError("; ".join(problems))
        return self


# --- Sends -------------------------------------------------------------------


def _send_shorthand(value: Any) -> Any:
    if isinstance(value, (int, float, str)) and not isinstance(value, bool):
        return {"level": value}
    return value


class Send(CuteyModel):
    """How a cue feeds one output: its level, and optionally an explicit matrix.

    Written as just a level (``mains: -6``) or in full:

        mains:
          level: -6
          matrix:          # output channel <- {file channel: dB}
            L: {1: 0}
            R: {2: 0}

    In an audio cue, a missing level means 0 dB and a missing matrix means
    the default mapping (see ``default_matrix``). In a fade cue, anything
    missing is left unchanged.
    """

    level: Level | None = None
    matrix: dict[Name, dict[PositiveInt, Level]] | None = None

    @model_serializer(mode="wrap")
    def serialize_model(
        self, handler: SerializerFunctionWrapHandler, info: SerializationInfo
    ) -> Any:
        data = handler(self)
        if isinstance(data, dict) and set(data) == {"level"}:
            return data["level"]
        return data


Sends = dict[Name, Annotated[Send, BeforeValidator(_send_shorthand)]]
"""Output id -> send."""


def default_matrix(file_channels: int, output_channels: Sequence[str]) -> dict[str, dict[int, float]]:
    """The routing used when a send gives no matrix.

    - A mono file goes to every channel of the output.
    - Into a one-channel output, every file channel is summed at -3 dB.
    - Otherwise channels pair up in order (file 1 -> first output channel,
      ...); extra file or output channels are left unrouted.
    """
    if file_channels == 1:
        return {ch: {1: 0.0} for ch in output_channels}
    if len(output_channels) == 1:
        return {output_channels[0]: {i: MONO_SUM_DB for i in range(1, file_channels + 1)}}
    return {ch: {i + 1: 0.0} for i, ch in enumerate(output_channels) if i < file_channels}


# --- Cues that play sound ----------------------------------------------------


class PlaybackCue(MediaCue):
    """A cue that plays a time-based file with sound: audio and video cues."""

    file_channels: PositiveInt | None = Field(
        None, description="Audio channels in the file. Read from the file when omitted."
    )
    start: Duration = Field(0.0, description="Where in the file to start playing.")
    end: Duration | None = Field(None, description="Where in the file to stop; the end if omitted.")
    play_count: PositiveInt = 1
    loop: bool = Field(False, description="Loop until stopped (overrides play_count).")
    rate: float = Field(1.0, gt=0)
    preserve_pitch: bool = True
    level: Level = Field(0.0, description="Main audio level, applied after the outputs.")
    outputs: Sends = Field(
        default_factory=dict,
        description="Where the sound plays. Empty: leave routing to the tool's default.",
    )

    @model_validator(mode="after")
    def check_times(self) -> PlaybackCue:
        if self.end is not None and self.end <= self.start:
            raise ValueError("end must be after start")
        return self

    def matrix_for(self, output: AudioOutput, file_channels: int | None = None) -> dict[str, dict[int, float]]:
        """The effective matrix into one output: explicit if given, else the default.

        Needs the file's channel count for the default; pass it if
        ``file_channels`` is not set on the cue.
        """
        send = self.outputs.get(output.id)
        if send is not None and send.matrix is not None:
            return send.matrix
        channels = self.file_channels or file_channels
        if channels is None:
            raise ValueError(f"{self.label()}: the file's channel count is needed for default routing")
        return default_matrix(channels, output.channels)


class AudioCue(PlaybackCue):
    """Plays an audio file."""

    type: Literal["audio"] = "audio"
