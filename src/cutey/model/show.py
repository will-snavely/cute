"""The top-level show document."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated, ClassVar, Literal

from pydantic import Field, model_validator

from cutey.model.audio import AudioSetup, PlaybackCue
from cutey.model.video import VideoSetup, VisualCue
from cutey.model.base import ContinueMode, CuteyModel, new_id
from cutey.model.cues import Cue, FadeCue, GroupCue, iter_cues
from cutey.model.media import DEFAULT_MEDIA_DIR, FolderFile, FolderName, GoogleDriveFolder, MediaCue
from cutey.model.triggers import CueTrigger, TimecodeSettings, TimecodeTrigger, timecode_frames
from cutey.units import CueId

FORMAT_VERSION = 1


class CueList(CuteyModel):
    """An ordered list of cues with its own GO button."""

    dump_first: ClassVar[tuple[str, ...]] = ("id",)

    id: CueId = Field(default_factory=new_id)
    name: str = ""
    timecode: TimecodeSettings | None = Field(
        None, description="Timecode input for this list's timecode triggers."
    )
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
    media_dir: Annotated[str, Field(min_length=1)] = Field(
        DEFAULT_MEDIA_DIR,
        description="Where media downloaded from a source URL is stored, relative to the show file.",
    )
    media_folders: dict[FolderName, GoogleDriveFolder] = Field(
        default_factory=dict,
        description="Named folders that cue sources can refer to: {folder: <name>, name: <file>}.",
    )
    audio: AudioSetup = Field(default_factory=AudioSetup)
    video: VideoSetup = Field(default_factory=VideoSetup)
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

        problems.extend(self._trigger_problems())
        problems.extend(self._media_problems())
        problems.extend(self._audio_problems())
        problems.extend(self._video_problems())
        return problems

    def media_path(self, cue: MediaCue) -> str:
        """Where a cue's file is (or will be once fetched), relative to the show file."""
        return cue.local_file(self.media_dir)

    def media_cues(self) -> Iterator[MediaCue]:
        return (cue for cue in self.walk() if isinstance(cue, MediaCue))

    def _media_problems(self) -> list[str]:
        """Two cues may share a file only if they agree on where it comes from."""
        problems: list[str] = []
        first: dict[str, MediaCue] = {}
        for cue in self.media_cues():
            if isinstance(cue.source, FolderFile) and cue.source.folder not in self.media_folders:
                problems.append(f"{cue.label()}'s source names unknown media folder {cue.source.folder!r}")
            path = self.media_path(cue)
            other = first.setdefault(path, cue)
            if other is cue:
                continue
            if other.source != cue.source:
                problems.append(
                    f"{other.label()} and {cue.label()} both use {path!r} but "
                    f"from different sources; give one of them its own 'file'"
                )
            elif cue.sha256 and other.sha256 and cue.sha256 != other.sha256:
                problems.append(f"{other.label()} and {cue.label()} give {path!r} different sha256s")
        return problems

    def warnings(self) -> list[str]:
        """Things that are allowed but probably mistakes (empty if none)."""
        return self._trigger_loops()

    def sequences(self) -> Iterator[list[Cue]]:
        """Every run of cues the playhead steps through: each list, and each group's cues."""
        for cue_list in self.cue_lists:
            yield cue_list.cues
        for cue in self.walk():
            if isinstance(cue, GroupCue):
                yield cue.cues

    def _trigger_problems(self) -> list[str]:
        problems: list[str] = []
        cue_ids = {cue.id for cue in self.walk()}
        for cue_list in self.cue_lists:
            for cue in cue_list.walk():
                for trigger in cue.triggers:
                    if isinstance(trigger, CueTrigger):
                        if trigger.cue == cue.id:
                            problems.append(f"{cue.label()} has a cue trigger on itself")
                        elif trigger.cue not in cue_ids:
                            problems.append(f"{cue.label()} has a cue trigger on unknown cue {trigger.cue!r}")
                    elif isinstance(trigger, TimecodeTrigger):
                        settings = cue_list.timecode
                        if settings is None:
                            problems.append(
                                f"{cue.label()} has a timecode trigger, but its cue list "
                                f"{cue_list.name or cue_list.id!r} has no timecode settings"
                            )
                        elif timecode_frames(trigger.time) >= settings.frames_per_second:
                            problems.append(
                                f"{cue.label()}: timecode {trigger.time} has more frames than "
                                f"{settings.fps:g} fps allows"
                            )
        return problems

    def _trigger_loops(self) -> list[str]:
        """Cycles of cues starting each other through continue modes and cue triggers."""
        starts: dict[str, list[str]] = {}  # cue id -> ids of cues it starts
        for sequence in self.sequences():
            for cue, following in zip(sequence, sequence[1:]):
                if cue.continue_mode is not ContinueMode.NONE:
                    starts.setdefault(cue.id, []).append(following.id)
        for cue in self.walk():
            for trigger in cue.triggers:
                if isinstance(trigger, CueTrigger):
                    starts.setdefault(trigger.cue, []).append(cue.id)

        labels = {cue.id: cue.label() for cue in self.walk()}
        loops: list[str] = []
        seen: set[frozenset[str]] = set()
        state: dict[str, int] = {}  # 1 = on the current path, 2 = finished
        path: list[str] = []

        def visit(id: str) -> None:
            state[id] = 1
            path.append(id)
            for nxt in starts.get(id, []):
                if state.get(nxt) == 1:
                    cycle = path[path.index(nxt):]
                    if frozenset(cycle) not in seen:
                        seen.add(frozenset(cycle))
                        chain = " -> ".join(labels[i] for i in [*cycle, nxt])
                        loops.append(f"these cues start each other in a loop: {chain}")
                elif nxt not in state:
                    visit(nxt)
            path.pop()
            state[id] = 2

        for id in list(starts):
            if id not in state:
                visit(id)
        return loops

    def _fade_problems(self, cue: FadeCue) -> list[str]:
        target = self.find(cue.target)
        if target is None or isinstance(target, GroupCue):
            return []
        if not isinstance(target, (PlaybackCue, VisualCue)):
            return [f"{cue.label()} can only fade an audio, video, image or group cue"]
        problems = []
        if (cue.fades_sound or cue.rate is not None) and not isinstance(target, PlaybackCue):
            problems.append(f"{cue.label()} fades sound or rate, but its target has no sound")
        if cue.fades_picture and not isinstance(target, VisualCue):
            problems.append(f"{cue.label()} fades the picture, but its target has none")
        return problems

    def _video_problems(self) -> list[str]:
        problems: list[str] = []
        for cue in self.walk():
            if isinstance(cue, VisualCue) and cue.stage is not None and self.video.stage(cue.stage) is None:
                problems.append(f"{cue.label()} plays on unknown stage {cue.stage!r}")
        return problems

    def _audio_problems(self) -> list[str]:
        problems: list[str] = []
        for cue in self.walk():
            if isinstance(cue, FadeCue):
                problems.extend(self._fade_problems(cue))
            if not isinstance(cue, (PlaybackCue, FadeCue)):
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
